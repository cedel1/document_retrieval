# Coding Guidelines

## General Guidelines

- **Follow PEP 8** for Python code style and formatting unless otherwise specified in this document and editor
  settings.
- **Use type hints** for function signatures and variable declarations where appropriate.
- **Write docstrings** for all public classes, methods, and functions using the Google style guide.
- **Use logging** instead of print statements for debugging and information messages.
- **Write unit tests** for all new features and bug fixes, following the testing guidelines in this document.
- **Run static analysis tools** (e.g., pylint, mypy) on your code before committing to catch potential issues early.
- **Run code formatters** (e.g., black) on your code before committing to ensure consistent formatting.
- **Observe SonarQube rules** for code quality and security, and address any issues raised by the analysis.
- **Do not duplicate code**; instead, refactor common functionality into reusable functions or classes.
- **Do not use global variables**; pass parameters explicitly to functions and methods.
- **Use exceptions** for error handling instead of returning error codes or special values.
- **Do not use generic exception handling** (e.g., `except Exception`) unless absolutely necessary; catch specific
  exceptions instead.
- **Use context managers** (e.g., `with` statements) for resource management
- **Use decorators** for cross-cutting concerns (e.g., logging, caching, authentication) instead of duplicating code
  in multiple places.
- **Use inheritance and composition** appropriately to promote code reuse and maintainability.
- **Format with `black` and check with `pylint`** (line length 120).
- **Update documentation** (e.g., README, docstrings) to reflect any changes made to the codebase.

## General Naming Convention

- **Use snake_case** for method names and variable names (e.g., `get_document_pages`, `output_base`,
  `set_next_getter`).
- **Avoid abbreviations** unless they are widely understood (e.g., `init` for initialization). Use snake case. 'init'
  is permissible, but `capnum` is not - use `capture_number`, `capability_number` and similar, depending on what `cap`
  in the abbreviation means.
- **Use descriptive names** that clearly indicate the purpose (e.g., `get_document_pages` is clearer than
  `get_pages`, `document_url` is clearer than `url`).
- **Avoid using reserved words** or built-in function names (e.g., `list`, `str`, `input`).
- **Use consistent naming** across the codebase for similar methods, variables and other items (e.g.,
  `get_document_pages` and
  `get_document_source` rather than `get_pages` and `fetch_document`, `document_url` and `config_file_path` rather than
  `doc_url` and `cfg_path`).

## Class Naming Convention

- **Use PascalCase** for class names (e.g., `DocumentParser`, `SimpleDomGetterMethod`).
- **For other types of objects** (e.g., exceptions, enums, dataclasses), use PascalCase as well (e.g.,
  `DocumentNotFoundError`,
  `DocumentType`, `DocumentMetadata`).
- **Follow the general naming convention** for method names and variable names (see above) within classes.

## Method Naming Convention

- **Observe the general naming convention** for method names (see above).
- **Use verbs** to indicate action (e.g., `get`, `set`, `init`, `output`).
- **is_ prefix**: Use `is_` prefix for methods that return a boolean value (e.g., `is_valid`, `is_empty`).

## Variable Naming Convention

- **Observe the general naming convention** for variable names (see above).

## Constant usage

- **Use UPPER_CASE** for constant names (e.g., `MAX_RETRIES`, `DEFAULT_TIMEOUT`).
- **Use descriptive names** that clearly indicate the constant's purpose (e.g., `MAX_RETRIES` is clearer than
  `MAX_RT`).
- **Use constants for values that do not change** (e.g., `MAX_RETRIES = 5`).

## Variable Usage

- **Don't use single-use variables** for saving values that are only used once. Instead, use the value directly in the
  expression (e.g., `if len(document_pages) > 0:` instead of `num_pages = len(document_pages); if num_pages > 0:`).

# Testing Guidelines

## Test Naming Convention

All test functions must follow this format:

```
test_{method_name}_{should|should_not}_{what_is_being_checked}
```

### Rules

1. **Start with `test_`** — required by pytest discovery.
2. **Include the method name** being tested (e.g., `output_base`, `get_document_pages`, `init`).
3. **Use `should` or `should_not`** to indicate expected behavior.
4. **Describe what is being checked** in snake_case after the should/should_not.

### Examples

- `test_output_base_should_truncate_filename_to_64_chars`
- `test_get_document_pages_should_retry_with_next_method_on_failure`
- `test_init_should_raise_type_error_when_instantiated_directly`
- `test_set_next_getter_should_raise_value_error_when_no_more_getters`
- `test_get_document_source_should_not_allow_args_other_than_int_type`

### Why

This convention makes test failures self-documenting. When a test fails, the name immediately tells you which method,
what behavior, and what condition was expected — without needing to read the test body.

## Exception Tests (Sonar python:S5778)

Only **one** call that can raise may be inside a `with pytest.raises(...)` block - otherwise it is unclear which call
raised and the test may pass by accident.

- Do all setup outside the block: constructing objects, building config files/paths, creating mocks, computing
  arguments.
- Inside the block put only the single call under test.
- Do not put two `pytest.raises` scenarios into one test; parametrize or split them.

```python
getter = SimpleDomGetterMethod({})  # setup outside

with pytest.raises(ValueError, match="Certificate validation failed"):
    getter.get_document_source(document_url)  # only the call under test
```

## General Test Style

- One behavior per test: do not assert two opposite outcomes in a single test; parametrize or split.
- Do not use `monkeypatch` in tests or fixtures. Use `unittest.mock.patch` / `patch.object` context managers (yielded
  from fixtures) or `responses` for HTTP.
- Move repeated setup into the area's `fixtures.py` (see `test/services/fixtures.py`) and import fixtures explicitly.
- Format with `black` and check with `pylint` (line length 120).
