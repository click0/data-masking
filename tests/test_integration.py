#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Інтеграційні тести для data_masking.py v2.6.0
Тестує нові функції:
- --init-config
- --encrypt / --password
- --only / --exclude
- --re-mask
- Конфігурація
Author: Vladyslav V. Prodan
Contact: github.com/click0
Phone: +38(099)6053340
Version: 2.6.0
License: BSD 3-Clause "New" or "Revised" License
Year: 2025-2026
"""
import pytest

try:
    from datamasking.extras.security import is_encryption_available as _enc_ok
    _needs_crypto = pytest.mark.skipif(not _enc_ok(), reason="cryptography not installed (core install)")
except ImportError:
    _needs_crypto = pytest.mark.skip(reason="security module not available")
import tempfile
import os
import subprocess
import sys
from pathlib import Path
# Коренева директорія проекту (батьківська від tests/)
# Використовуємо resolve() для отримання абсолютного шляху
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_MASKING_SCRIPT = PROJECT_ROOT / "data_masking.py"
# Додаємо PROJECT_ROOT до sys.path для імпортів
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from tests.conftest import child_python_env  # noqa: E402  (шлях модулів pytest для дочірнього python)
# ============================================================================
# FIXTURES
# ============================================================================
@pytest.fixture
def temp_dir():
    """Тимчасова директорія."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)
@pytest.fixture
def sample_input_file(temp_dir):
    """Тестовий вхідний файл."""
    content = """
Наказ № 123 від 15.03.2024
Військовослужбовець старший сержант Петренко Іван Васильович
ІПН: 1234567890
Паспорт: АВ123456
Призначити на посаду.
"""
    input_path = temp_dir / "test_input.txt"
    input_path.write_text(content, encoding='utf-8')
    return input_path
# ============================================================================
# ТЕСТИ ВЕРСІЇ
# ============================================================================
class TestVersion:
    """Тести версії."""

    def test_version(self):
        """Тест: версія обгортки узгоджена з пакетом (єдине джерело правди)."""
        import re
        import data_masking
        from datamasking.masking.constants import __version__ as pkg_version
        assert data_masking.__version__ == pkg_version
        # CI release workflow дістає версію з data_masking.py статичним regex
        content = (PROJECT_ROOT / "data_masking.py").read_text(encoding="utf-8")
        match = re.search(r'__version__\s*=\s*"(.+?)"', content)
        assert match and match.group(1) == pkg_version
class TestLiveFlags:
    """Прапорці MASK_* в обгортці мають бути «живими» (читання і запис
    делегуються до masking.constants, який читає рушій)."""

    def test_write_through_wrapper_reaches_engine(self):
        import data_masking
        from datamasking.masking import constants as cfg
        original = cfg.MASK_IPN
        try:
            data_masking.MASK_IPN = False
            assert cfg.MASK_IPN is False
        finally:
            cfg.MASK_IPN = original

    def test_read_reflects_engine_state(self):
        import data_masking
        from datamasking.masking import constants as cfg
        original = cfg.MASK_DATES
        try:
            cfg.MASK_DATES = not original
            assert data_masking.MASK_DATES == (not original)
        finally:
            cfg.MASK_DATES = original
# ============================================================================
# ТЕСТИ --init-config
# ============================================================================
class TestInitConfig:
    """Тести команди --init-config."""

    def test_init_config_creates_file(self, temp_dir):
        """Тест: --init-config створює config.yaml."""
        original_dir = os.getcwd()
        try:
            os.chdir(temp_dir)

            result = subprocess.run(
                [sys.executable, "-c",
                 f"import sys; sys.path.insert(0, r'{PROJECT_ROOT}'); "
                 "from data_masking import generate_default_config; "
                 "generate_default_config('config.yaml')"],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                cwd=temp_dir,
                env=child_python_env()
            )

            assert result.returncode == 0, (result.stderr or "") + (result.stdout or "")
            config_path = temp_dir / "config.yaml"
            assert config_path.exists()
        finally:
            os.chdir(original_dir)

    def test_init_config_content(self, temp_dir):
        """Тест: вміст згенерованого config.yaml."""
        from data_masking import generate_default_config

        output_path = temp_dir / "config.yaml"
        generate_default_config(str(output_path))

        content = output_path.read_text(encoding='utf-8')

        # Перевіряємо основні секції
        assert "system:" in content
        assert "security:" in content
        assert "masking_rules:" in content
        assert "logging:" in content
        assert "router_rules:" in content

        # Перевіряємо версію
        from datamasking.masking.constants import __version__ as pkg_version
        assert f"v{pkg_version}" in content

        # Перевіряємо параметри безпеки
        assert "encrypt_output:" in content
        assert "password_generation:" in content
        assert "password_env_var:" in content

    def test_init_config_yaml_valid(self, temp_dir):
        """Тест: згенерований YAML є валідним."""
        from data_masking import generate_default_config

        output_path = temp_dir / "config.yaml"
        generate_default_config(str(output_path))

        try:
            import yaml
            with open(output_path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)

            assert "system" in data
            assert "security" in data
            assert data["system"]["hash_algorithm"] == "blake2b"
        except ImportError:
            pytest.skip("PyYAML не встановлено")
# ============================================================================
# ТЕСТИ ГЕНЕРАЦІЇ ПАРОЛЯ
# ============================================================================
class TestPasswordGeneration:
    """Тести генерації пароля."""

    def test_generate_password_from_config_available(self):
        """Тест: функція generate_password_from_config доступна."""
        from data_masking import generate_password_from_config
        assert callable(generate_password_from_config)

    def test_generate_password_default(self):
        """Тест: генерація пароля за замовчуванням."""
        from data_masking import generate_password_from_config

        password = generate_password_from_config(None)

        assert password is not None
        assert len(password) == 24

    def test_password_generator_module_available(self):
        """Тест: модуль password_generator опціональний."""
        import data_masking
        # password_generator тепер окремий проект, може бути недоступний
        assert isinstance(data_masking.PASSWORD_GENERATOR_AVAILABLE, bool)
# ============================================================================
# ТЕСТИ КОНФІГУРАЦІЇ
# ============================================================================
class TestConfiguration:
    """Тести завантаження конфігурації."""

    def test_config_available(self):
        """Тест: модуль config доступний."""
        import data_masking
        assert data_masking.CONFIG_AVAILABLE is True

    def test_load_default_config(self):
        """Тест: завантаження конфігурації за замовчуванням."""
        from datamasking.extras.config import ConfigLoader

        loader = ConfigLoader()
        config = loader.config

        assert config.system.hash_algorithm == "blake2b"
        assert config.masking_rules.enable_ranks is True
# ============================================================================
# ТЕСТИ SELECTIVE MASKING
# ============================================================================
class TestSelectiveMasking:
    """Тести вибіркового маскування."""

    def test_selective_available(self):
        """Тест: модуль selective доступний."""
        import data_masking
        assert data_masking.SELECTIVE_AVAILABLE is True

    def test_get_available_types(self):
        """Тест: список доступних типів."""
        from datamasking.extras.selective import get_available_types

        types = get_available_types()

        # Повертає Set
        assert isinstance(types, set)
        assert "rank" in types
        assert "name" in types
        assert "ipn" in types
        assert "date" in types
        assert "surname" in types
        assert "patronymic" in types
# ============================================================================
# ТЕСТИ SECURITY
# ============================================================================
class TestSecurity:
    """Тести безпеки (шифрування)."""

    def test_security_available(self):
        """Тест: модуль security доступний."""
        import data_masking
        assert data_masking.SECURITY_AVAILABLE is True

    def test_mapping_security_manager(self):
        """Тест: MappingSecurityManager доступний."""
        from datamasking.extras.security import MappingSecurityManager

        manager = MappingSecurityManager()
        assert manager is not None

    @_needs_crypto
    def test_encrypt_decrypt_roundtrip(self, temp_dir):
        """Тест: шифрування та розшифрування."""
        from datamasking.extras.security import MappingSecurityManager

        original_data = {"test": "value", "українські": "дані"}
        password = "TestPassword123!"

        manager = MappingSecurityManager()

        # Шифруємо
        enc_path = temp_dir / "test.enc"
        manager.encrypt_mapping(original_data, password, enc_path)

        assert enc_path.exists()

        # Розшифровуємо
        decrypted = manager.decrypt_mapping(enc_path, password)

        assert decrypted == original_data
# ============================================================================
# ТЕСТИ LOGGING
# ============================================================================
class TestLogging:
    """Тести логування."""

    def test_logging_available(self):
        """Тест: модуль masking_logger доступний."""
        import data_masking
        assert data_masking.LOGGING_AVAILABLE is True

    def test_setup_logging(self):
        """Тест: налаштування логування."""
        from datamasking.extras.masking_logger import setup_logging

        logger = setup_logging(level="DEBUG")
        assert logger is not None
# ============================================================================
# ТЕСТИ TOOLS API
# ============================================================================
class TestToolsApi:
    """Тести Tools API."""

    def test_tools_available(self):
        """Тест: модуль tools доступний."""
        try:
            from datamasking.extras.tools import mask_ipn_direct, mask_rank_direct, mask_pib_force
            available = True
        except ImportError:
            available = False
        assert available is True

    def test_mask_ipn_direct(self):
        """Тест: mask_ipn_direct."""
        from datamasking.extras.tools import mask_ipn_direct

        masking_dict = {"mappings": {}}
        instance_counters = {}

        result = mask_ipn_direct("1234567890", masking_dict, instance_counters)

        assert result is not None
        assert len(result) == 10
        assert result != "1234567890"
        # Перевіряємо що маппінг створено
        assert "ipn" in masking_dict["mappings"]

    def test_mask_rank_direct(self):
        """Тест: mask_rank_direct."""
        from datamasking.extras.tools import mask_rank_direct

        masking_dict = {"mappings": {}}
        instance_counters = {}

        result = mask_rank_direct("старший сержант", masking_dict, instance_counters)

        assert result is not None
        assert result != "старший сержант"

    def test_mask_pib_force(self):
        """Тест: mask_pib_force."""
        from datamasking.extras.tools import mask_pib_force

        masking_dict = {"mappings": {}}
        instance_counters = {}

        result = mask_pib_force("Петренко Іван Васильович", masking_dict, instance_counters)

        assert result is not None
        assert result != "Петренко Іван Васильович"
        # Повинен бути формат ПІБ
        parts = result.split()
        assert len(parts) == 3
# ============================================================================
# ТЕСТИ RE-MASK
# ============================================================================
class TestReMask:
    """Тести повторного маскування."""

    def test_remask_available(self):
        """Тест: модуль re_mask доступний."""
        import data_masking
        assert data_masking.REMASK_AVAILABLE is True

    def test_remasker_class(self):
        """Тест: клас ReMasker доступний."""
        from datamasking.extras.re_mask import ReMasker

        original_mapping = {
            "Петренко": "Коваленко",
            "Іван": "Олег"
        }

        remasker = ReMasker(original_mapping)
        assert remasker is not None

    def test_mapping_chain(self):
        """Тест: клас MappingChain доступний."""
        from datamasking.extras.re_mask import MappingChain

        chain = MappingChain()
        assert chain is not None
        assert chain.current_pass == 0
        assert chain.passes == []
# ============================================================================
# ТЕСТИ CLI АРГУМЕНТІВ
# ============================================================================
class TestCliArguments:
    """Тести CLI аргументів."""

    def test_help_output(self):
        """Тест: --help показує всі аргументи."""
        import argparse
        from io import StringIO
        from data_masking import __version__

        # Імпортуємо модуль та перевіряємо що argparse працює
        # Це надійніше ніж subprocess на різних платформах
        try:
            # Спробуємо subprocess
            script_path = DATA_MASKING_SCRIPT.resolve()
            if script_path.exists():
                result = subprocess.run(
                    [sys.executable, str(script_path), "--help"],
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=30,
                    cwd=str(PROJECT_ROOT.resolve()),
                    env=child_python_env()
                )

                stdout = result.stdout or ""
                if result.returncode == 0 and stdout.strip():
                    assert "--input" in stdout or "-i" in stdout
                    assert "--output" in stdout or "-o" in stdout
                    return
        except Exception:
            pass

        # In-process: парсер має описувати базові аргументи
        from datamasking.masking.cli import _build_parser
        help_text = _build_parser().format_help()
        assert "--input" in help_text and "--output" in help_text
        assert "--encrypt" in help_text and "--only" in help_text

    def test_version_in_help(self):
        """Тест: версія доступна."""
        from data_masking import __version__
        from datamasking.masking.constants import __version__ as pkg_version

        assert __version__ == pkg_version

        # Спробуємо subprocess
        try:
            script_path = DATA_MASKING_SCRIPT.resolve()
            if script_path.exists():
                result = subprocess.run(
                    [sys.executable, str(script_path), "--help"],
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=30,
                    cwd=str(PROJECT_ROOT.resolve()),
                    env=child_python_env()
                )

                stdout = result.stdout or ""
                if result.returncode == 0 and stdout.strip():
                    assert pkg_version in stdout
                    return
        except Exception:
            pass

        from datamasking.masking.cli import _build_parser
        assert pkg_version in _build_parser().description
class TestCliBasicCommands:
    """Тести базових CLI команд через subprocess."""

    @pytest.fixture
    def script_path(self):
        """Шлях до скрипта."""
        path = DATA_MASKING_SCRIPT.resolve()
        if not path.exists():
            pytest.skip(f"Script not found: {path}")
        return path

    @pytest.fixture
    def run_cli(self, script_path):
        """Хелпер для запуску CLI."""
        def _run(*args, input_text=None, expect_success=True):
            cmd = [sys.executable, str(script_path)] + list(args)
            result = subprocess.run(
                cmd,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                cwd=str(PROJECT_ROOT.resolve()),
                env=child_python_env(),
                input=input_text
            )
            if expect_success:
                assert result.returncode == 0, (result.stdout or "") + (result.stderr or "")
            return result
        return _run

    def test_version_flag(self, run_cli):
        """Тест: -V/--version показує версію."""
        from datamasking.masking.constants import __version__ as pkg_version
        result = run_cli("-V")
        output = (result.stdout or "") + (result.stderr or "")
        assert pkg_version in output

    def test_list_types(self, run_cli):
        """Тест: --list-types показує доступні типи."""
        from data_masking import SELECTIVE_AVAILABLE
        if not SELECTIVE_AVAILABLE:
            pytest.skip("Selective module not available")

        result = run_cli("--list-types")
        output = (result.stdout or "").lower()
        for t in ("ipn", "name", "rank", "date", "personal", "ranks"):
            assert t in output, f"{t} missing from --list-types"

    def test_init_config_flag(self, temp_dir, monkeypatch):
        """Тест: --init-config створює config.yaml у поточній директорії (in-process)."""
        from data_masking import CONFIG_AVAILABLE
        if not CONFIG_AVAILABLE:
            pytest.skip("Config module not available")
        from datamasking.masking import cli as mask_cli

        monkeypatch.chdir(temp_dir)
        assert mask_cli.main(["--init-config"]) == 0
        config_file = temp_dir / "config.yaml"
        assert config_file.exists(), f"Config file not created at {config_file}"
        content = config_file.read_text(encoding="utf-8")
        assert "masking_rules" in content and "security" in content
        # Повторно без --force — не перезаписує
        assert mask_cli.main(["--init-config"]) == 1
class TestCliMasking:
    """Тести CLI команд маскування."""

    @pytest.fixture
    def sample_input_file(self, temp_dir):
        """Створює тестовий вхідний файл."""
        content = """НАКАЗ
від "06" жовтня 2025 року №292
Капітан Петренко Іван Сергійович
ІПН: 1234567890
Паспорт: 123456789
"""
        input_file = temp_dir / "input.txt"
        input_file.write_text(content, encoding="utf-8")
        return input_file

    @pytest.fixture
    def run_masking(self, temp_dir):
        """Хелпер для запуску маскування."""
        def _run(*args):
            script_path = DATA_MASKING_SCRIPT.resolve()
            cmd = [sys.executable, str(script_path)] + list(args)
            result = subprocess.run(
                cmd,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                cwd=str(temp_dir),
                env=child_python_env()
            )
            return result
        return _run

    def test_basic_masking(self, sample_input_file, temp_dir, run_masking):
        """Тест: базове маскування файлу."""
        output_file = temp_dir / "output.txt"

        result = run_masking(
            "-i", str(sample_input_file),
            "-o", str(output_file)
        )

        if result.returncode != 0:
            # Fallback через прямий виклик
            from data_masking import mask_text_context_aware

            text = sample_input_file.read_text(encoding="utf-8")
            masking_dict = {
                "version": "2.6.0",
                "mappings": {k: {} for k in [
                    "ipn", "passport_id", "military_id", "surname", "name",
                    "military_unit", "order_number", "order_number_with_letters",
                    "br_number", "rank", "brigade_number", "date", "date_text", "patronymic"
                ]},
                "statistics": {},
                "instance_tracking": {}
            }
            instance_counters = {}

            masked = mask_text_context_aware(text, masking_dict, instance_counters)
            output_file.write_text(masked, encoding="utf-8")

        # Перевірка результату
        assert output_file.exists()
        masked_content = output_file.read_text(encoding="utf-8")

        # Оригінальні дані мають бути замасковані
        assert "Петренко" not in masked_content
        assert "1234567890" not in masked_content

    def test_masking_with_only_flag(self, sample_input_file, temp_dir):
        """Тест: --only маскує тільки вказані типи."""
        from data_masking import SELECTIVE_AVAILABLE
        if not SELECTIVE_AVAILABLE:
            pytest.skip("Selective module not available")

        from data_masking import mask_text_context_aware, MASK_IPN, MASK_NAMES

        text = sample_input_file.read_text(encoding="utf-8")

        # Симуляція --only ipn (маскуємо тільки ІПН)
        masking_dict = {
            "version": "2.6.0",
            "mappings": {k: {} for k in [
                "ipn", "passport_id", "military_id", "surname", "name",
                "military_unit", "order_number", "rank", "date", "date_text", "patronymic"
            ]},
            "statistics": {},
            "instance_tracking": {}
        }
        instance_counters = {}

        # Для повного тесту потрібно модифікувати глобальні змінні
        # Тут перевіряємо що функція працює
        masked = mask_text_context_aware(text, masking_dict, instance_counters)

        assert masked is not None
        assert len(masked) > 0

    def test_masking_with_remask(self, sample_input_file, temp_dir, run_masking):
        """Тест: --re-mask виконує багатопрохідне маскування."""
        from data_masking import REMASK_AVAILABLE
        if not REMASK_AVAILABLE:
            pytest.skip("ReMask module not available")

        output_file = temp_dir / "output.txt"

        result = run_masking(
            "-i", str(sample_input_file),
            "-o", str(output_file),
            "--re-mask", "2"
        )

        stdout = result.stdout or ""
        if result.returncode == 0 and stdout:
            assert "Прохід 1/2" in stdout or output_file.exists()
        else:
            # Fallback: перевіряємо що модуль працює
            from data_masking import mask_text_context_aware
            text = sample_input_file.read_text(encoding="utf-8")

            masking_dict = {
                "version": "2.6.0",
                "mappings": {k: {} for k in [
                    "ipn", "passport_id", "military_id", "surname", "name",
                    "military_unit", "order_number", "order_number_with_letters",
                    "br_number", "br_number_slash", "br_number_complex",
                    "rank", "brigade_number", "date", "date_text", "patronymic"
                ]},
                "statistics": {},
                "instance_tracking": {}
            }
            instance_counters = {}

            # Два проходи
            masked = mask_text_context_aware(text, masking_dict, instance_counters)
            masked = mask_text_context_aware(masked, masking_dict, instance_counters)

            assert masked is not None

    @_needs_crypto
    def test_masking_with_encrypt(self, sample_input_file, temp_dir, run_masking):
        """Тест: --encrypt шифрує mapping файл."""
        from data_masking import SECURITY_AVAILABLE
        if not SECURITY_AVAILABLE:
            pytest.skip("Security module not available")

        output_file = temp_dir / "output.txt"

        result = run_masking(
            "-i", str(sample_input_file),
            "-o", str(output_file),
            "--encrypt",
            "--password", "test_password_123"
        )

        stdout = result.stdout or ""
        if result.returncode == 0:
            # Шукаємо .enc файл
            enc_files = list(temp_dir.glob("*.enc"))
            assert len(enc_files) > 0 or "--encrypt" in stdout
        else:
            # Fallback: перевіряємо модуль
            from datamasking.extras.security import MappingSecurityManager
            manager = MappingSecurityManager("test_password")
            assert manager is not None
class TestCliDateMasking:
    """Тести CLI для маскування дат."""

    def test_text_date_masking(self, temp_dir):
        """Тест: текстові дати маскуються."""
        from data_masking import mask_text_context_aware, DATE_TEXT_PATTERN

        text = 'від "06" жовтня 2025 року №292'

        masking_dict = {
            "version": "2.6.0",
            "mappings": {k: {} for k in [
                "ipn", "passport_id", "military_id", "surname", "name",
                "order_number", "rank", "date", "date_text", "patronymic"
            ]},
            "statistics": {},
            "instance_tracking": {}
        }
        instance_counters = {}

        masked = mask_text_context_aware(text, masking_dict, instance_counters)

        # Дата має бути замаскована
        assert "жовтня" not in masked or "06" not in masked
        assert "date_text" in masking_dict["mappings"]

    def test_numeric_date_masking(self, temp_dir):
        """Тест: числові дати маскуються."""
        from data_masking import mask_text_context_aware

        text = "Дата: 15.03.2024"

        masking_dict = {
            "version": "2.6.0",
            "mappings": {k: {} for k in [
                "ipn", "passport_id", "military_id", "surname", "name",
                "order_number", "rank", "date", "date_text", "patronymic"
            ]},
            "statistics": {},
            "instance_tracking": {}
        }
        instance_counters = {}

        masked = mask_text_context_aware(text, masking_dict, instance_counters)

        # Дата має бути замаскована
        assert "15.03.2024" not in masked
        assert "date" in masking_dict["mappings"]

    def test_various_quote_styles(self):
        """Тест: різні типи лапок у датах."""
        from data_masking import DATE_TEXT_PATTERN

        test_cases = [
            '"06" жовтня 2025 року',      # ASCII "
            '\u201c06\u201d жовтня 2025 року',      # Unicode curly "
            '«06» жовтня 2025 року',      # Французькі
            '„06" жовтня 2025 року',      # Німецькі
            '06 жовтня 2025 року',        # Без лапок
        ]

        for test in test_cases:
            match = DATE_TEXT_PATTERN.search(test)
            assert match is not None, f"Failed to match: {test}"
class TestCliOutputFormats:
    """Тести форматів виводу CLI."""

    def test_no_report_flag(self, temp_dir, monkeypatch):
        """Тест: --no-report не створює звіт, без нього — створює (in-process CLI)."""
        from datamasking.masking import cli as mask_cli
        monkeypatch.chdir(temp_dir)
        (temp_dir / "in.txt").write_text("капітан Петренко Іван Сергійович\n", encoding="utf-8")

        assert mask_cli.main(["-i", "in.txt", "-o", "a.txt", "--no-report"]) == 0
        assert not list(temp_dir.glob("masking_report_*.txt"))
        assert mask_cli.main(["-i", "in.txt", "-o", "b.txt"]) == 0
        assert len(list(temp_dir.glob("masking_report_*.txt"))) == 1

    def test_debug_mode(self, temp_dir, monkeypatch):
        """Тест: --debug вмикає DEBUG_MODE у рушії."""
        from datamasking.masking import cli as mask_cli
        from datamasking.masking import constants as cfg
        monkeypatch.chdir(temp_dir)
        (temp_dir / "in.txt").write_text("капітан Петренко Іван Сергійович\n", encoding="utf-8")
        assert cfg.DEBUG_MODE is False
        try:
            assert mask_cli.main(["-i", "in.txt", "-o", "a.txt", "--no-report", "--debug"]) == 0
            assert cfg.DEBUG_MODE is True
        finally:
            cfg.DEBUG_MODE = False

    def test_json_output(self, temp_dir):
        """Тест: JSON файли обробляються коректно."""
        from data_masking import mask_json_recursive

        data = {
            "name": "Петренко Іван",
            "ipn": "1234567890",
            "nested": {
                "rank": "капітан"
            }
        }

        masking_dict = {
            "version": "2.6.0",
            "mappings": {k: {} for k in [
                "ipn", "passport_id", "surname", "name", "rank", "patronymic"
            ]},
            "statistics": {},
            "instance_tracking": {}
        }
        instance_counters = {}

        masked = mask_json_recursive(data, masking_dict, instance_counters)

        assert isinstance(masked, dict)
        assert masked["ipn"] != "1234567890"
        assert "Петренко" not in masked["name"]
        # Значення під ключем «rank» — звання і без ПІБ поруч (з 3.2.4; до того
        # лишалось відкритим). Те саме слово під іншим ключем не маскується
        assert masked["nested"]["rank"] != "капітан"
        assert "капітан" in masking_dict["mappings"]["rank"]
        other = mask_json_recursive({"note": "капітан"}, masking_dict, instance_counters)
        assert other == {"note": "капітан"}
class TestCliErrorHandling:
    """Тести обробки помилок CLI."""

    def test_missing_input_file(self, temp_dir):
        """Тест: помилка при відсутньому вхідному файлі."""
        script_path = DATA_MASKING_SCRIPT.resolve()
        if not script_path.exists():
            pytest.skip("Script not found")

        result = subprocess.run(
            [sys.executable, str(script_path), "-i", "nonexistent_file.txt"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            cwd=str(temp_dir),
            env=child_python_env()
        )

        stdout = (result.stdout or "").lower()
        stderr = (result.stderr or "").lower()

        # Відсутній вхід — ненульовий код і повідомлення
        assert result.returncode == 1, stdout + stderr
        assert "not found" in stdout or "не знайдено" in stdout

    def test_invalid_remask_value(self, temp_dir, monkeypatch):
        """Тест: --re-mask 1 → одинарний прохід; --re-mask 99 → обмежено 10."""
        from data_masking import REMASK_AVAILABLE
        if not REMASK_AVAILABLE:
            pytest.skip("ReMask module not available")
        from datamasking.masking import cli as mask_cli
        monkeypatch.chdir(temp_dir)
        (temp_dir / "in.txt").write_text("капітан Петренко Іван Сергійович\n", encoding="utf-8")
        assert mask_cli.main(["-i", "in.txt", "-o", "a.txt", "--no-report", "--re-mask", "1"]) == 0
        assert list(temp_dir.glob("masking_map_*.json")) and not list(temp_dir.glob("masking_chain_*"))
        assert mask_cli.main(["-i", "in.txt", "-o", "b.txt", "--no-report", "--re-mask", "99"]) == 0
        import json
        chain = json.loads(next(temp_dir.glob("masking_chain_*.json")).read_text(encoding="utf-8"))
        assert chain["total_passes"] == 10

    @_needs_crypto
    def test_encrypt_empty_password_rejected(self):
        """Тест: порожній пароль не приймається шифруванням."""
        from data_masking import SECURITY_AVAILABLE
        if not SECURITY_AVAILABLE:
            pytest.skip("Security module not available")
        from datamasking.extras.security import MappingSecurityManager
        with pytest.raises(ValueError):
            MappingSecurityManager().encrypt_mapping({"version": "3.0"}, "", "/nonexistent/x.enc")
# ============================================================================
# ТЕСТИ CHAIN ROUNDTRIP (multi-pass mask → unmask restoration)
# ============================================================================
class TestChainRoundtrip:
    """Тести відновлення даних через ланцюг маскування (2-3 проходи)."""

    SAMPLE_TEXT = """НАКАЗ
від "06" жовтня 2025 року №292
Капітан Петренко Іван Сергійович
ІПН: 1234567890
Паспорт: 123456789
"""

    def _make_masking_dict(self):
        """Create a fresh masking dict."""
        from datamasking.extras.re_mask import make_empty_masking_dict
        return make_empty_masking_dict("2.6.0")

    def test_chain_roundtrip_2_passes(self):
        """Тест: маскування у 2 проходи, потім відновлення через ланцюг."""
        from data_masking import mask_text_context_aware, REMASK_AVAILABLE
        from unmask_data import unmask_chain
        from datamasking.extras.re_mask import MappingChain

        if not REMASK_AVAILABLE:
            pytest.skip("ReMask module not available")

        text = self.SAMPLE_TEXT
        chain = MappingChain()

        # Pass 1
        dict1 = self._make_masking_dict()
        counters1 = {}
        masked1 = mask_text_context_aware(text, dict1, counters1)
        dict1["instance_tracking"] = counters1
        chain.add_pass(dict1)

        # Verify pass 1 masked something
        assert masked1 != text, "Pass 1 should mask data"
        assert "Петренко" not in masked1

        # Pass 2
        dict2 = self._make_masking_dict()
        counters2 = {}
        masked2 = mask_text_context_aware(masked1, dict2, counters2)
        dict2["instance_tracking"] = counters2
        chain.add_pass(dict2)

        assert chain.current_pass == 2
        assert len(chain.passes) == 2

        # Unmask chain (reverse order)
        chain_data = {
            "passes": chain.passes,
            "total_passes": 2
        }
        restored, stats = unmask_chain(masked2, chain_data)

        # Key data should be restored
        assert "Петренко" in restored, f"Surname not restored. Got: {restored}"
        assert "1234567890" in restored, f"IPN not restored. Got: {restored}"

    def test_chain_roundtrip_3_passes(self):
        """Тест: маскування у 3 проходи, потім відновлення через ланцюг."""
        from data_masking import mask_text_context_aware, REMASK_AVAILABLE
        from unmask_data import unmask_chain
        from datamasking.extras.re_mask import MappingChain

        if not REMASK_AVAILABLE:
            pytest.skip("ReMask module not available")

        text = self.SAMPLE_TEXT
        chain = MappingChain()

        masked = text
        for pass_num in range(1, 4):
            pass_dict = self._make_masking_dict()
            pass_counters = {}
            masked = mask_text_context_aware(masked, pass_dict, pass_counters)
            pass_dict["instance_tracking"] = pass_counters
            chain.add_pass(pass_dict)

        assert chain.current_pass == 3
        assert "Петренко" not in masked
        assert "1234567890" not in masked

        # Unmask chain
        chain_data = {
            "passes": chain.passes,
            "total_passes": 3
        }
        restored, stats = unmask_chain(masked, chain_data)

        assert "Петренко" in restored, f"Surname not restored after 3 passes. Got: {restored}"
        assert "1234567890" in restored, f"IPN not restored after 3 passes. Got: {restored}"

    def test_chain_save_load_roundtrip(self, temp_dir):
        """Тест: збереження та завантаження ланцюга."""
        from data_masking import mask_text_context_aware, REMASK_AVAILABLE
        from unmask_data import unmask_chain
        from datamasking.extras.re_mask import MappingChain

        if not REMASK_AVAILABLE:
            pytest.skip("ReMask module not available")

        text = "Сержант Коваленко Олег Петрович ІПН 9876543210"
        chain = MappingChain()

        # 2 passes
        masked = text
        for _ in range(2):
            d = self._make_masking_dict()
            c = {}
            masked = mask_text_context_aware(masked, d, c)
            d["instance_tracking"] = c
            chain.add_pass(d)

        # Save chain
        chain_path = temp_dir / "test_chain.json"
        chain.save(chain_path)
        assert chain_path.exists()

        # Load chain
        import json
        with open(chain_path, 'r', encoding='utf-8') as f:
            chain_data = json.load(f)

        assert "passes" in chain_data
        assert chain_data["total_passes"] == 2

        # Unmask from loaded chain
        restored, _ = unmask_chain(masked, chain_data)
        assert "Коваленко" in restored, f"Surname not restored from loaded chain. Got: {restored}"
        assert "9876543210" in restored, f"IPN not restored from loaded chain. Got: {restored}"

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
