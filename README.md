# document_retrieval

Python tooling for retrieving high-resolution scans from Kramerius-based digital libraries, including DSMO /
Digitalni studovna (Kramerius 5) and VSUP / UMPRUM (Kramerius 7). The project reads document URLs from a text file,
resolves the right library backend, discovers page UUIDs, and downloads full images directly or through `dezoomify-rs`.

## Features

- Batch processing of multiple documents from a single input file
- Multiprocessing support for parallel document preprocessing
- Concurrent downloads across logical libraries, with sequential documents and pages within each library
- Library-based URL dispatch via `LibraryFactory`
- Automatic page discovery for Kramerius 5 and REST-only Kramerius 7 repositories
- Direct full-resolution image downloads for Kramerius 7, with dezoomify-rs for tiled images
- Configurable integer-second delays before page download attempts
- Per-library output layout under a shared base output directory
- Custom dezoomify-rs binary path and extra dezoomify arguments
- Optional TOML config file holding the command-line values, with library-dependent settings
- Website certificate validation on by default; opt out with `--allow-insecure` (globally or per library)
- Comprehensive logging support with `--verbose`
- Selenium-based page discovery hooks for JavaScript-rendered content

## Installation

### Python dependencies

```bash
uv sync
```

### dezoomify-rs

Install the binary and ensure it is available on `PATH`:

```bash
brew install dezoomify-rs
```

Or download the executable from the project releases page:
https://github.com/lovasoa/dezoomify-rs/releases

If the binary is not in `PATH`, pass it explicitly with `--dezoomify-path`.
It is not needed for VSUP pages served as full images; their downloads ignore dezoomify-specific options.

## Usage

The script expects a text file with one document URL per line. Blank lines and lines starting with `#` are ignored.
An input file without URLs produces a warning and exits successfully.

Missing document metadata is treated as empty. Unexpected non-string REST metadata is reported, and other retrieval
methods are tried where available.

Recognized certificate verification failures produce a warning for each failed request; `--verbose` also shows the
diagnostic details. Other retrieval methods are still tried. Certificate validation is never disabled automatically.
See [Known issues](#known-issues) for a limitation affecting `dezoomify-rs` on macOS and Windows.

The final summary lists failed documents and page download counts. A document fails if any requested page fails, or if
its properties file cannot be created. Existing document output directories are never overwritten. The command exits
with status 1 if any document fails, or 0 when all documents succeed (or there are no URLs).

### Stopping downloads

During the download phase, Ctrl+C requests a graceful stop across all libraries. Pending page delays are interrupted
without starting those downloads, and no further pages or documents are started. Already-active pages finish before
the command exits with status 130. Repeated Ctrl+C presses do not force termination. Catchable SIGTERM requests the
same stop on Linux/macOS, with exit status 143.

Graceful Ctrl+C has the same behavior on Linux, macOS and Windows. SIGTERM is not a portable graceful-stop mechanism
on Windows; an IDE Stop button may interrupt, terminate, or forcibly kill processes depending on its settings.
Forced termination cannot guarantee cleanup. This behavior applies to downloads, not the earlier preprocessing phase.

Existing timeouts are unchanged: dezoomify-rs has a five-minute execution timeout; HTTP has a 30-second request/read
timeout, not a total page deadline. An active HTTP stream can therefore keep graceful shutdown waiting longer.
Completed images are retained, and normal failed-download partial-file cleanup is unchanged. Stopping does not add
resume support or permit reusing an existing document directory.

### Running the command

Commands run through `uv run`, which uses the project's `.venv` without manual activation.

```bash
uv run python document_retrieval.py --documents_file documents.txt
```

### Arguments

- `--config`: Path to a TOML config file (see [Configuration file](#configuration-file)); a missing file is an error
- `--documents_file` (required on the command line or in the config file): Path to a file containing document URLs, one
  per line
- `--verbose` / `--no-verbose`: Enable or disable debug logging; `--no-verbose` overrides `verbose = true` from the
  config file
- `--processes`: Number of processes for document preprocessing (default: number of processor cores); does not
  control library download threads
- `--output`: Base output directory for downloaded files (default: `output`)
- `--allow-insecure` / `--no-allow-insecure`: Disable or (re-)enable website certificate validation (default:
  certificates are validated). An explicit value overrides the config file, including library tables. When validation
  is disabled, `--accept-invalid-certs` is also passed to `dezoomify-rs`. **Security note:** with validation disabled
  the connection can be intercepted or spoofed; use it only for sites you trust.
- `--images-subfolder`: Name of a subfolder inside each document folder into which the page images are downloaded;
  `properties.txt` stays in the document folder. It must be a single folder name valid on all platforms (no path
  separators, no reserved names like `CON` or `properties.txt`, no trailing dots or spaces, no characters like `:` or
  `?`). Without it, images are placed directly in the document folder. The download fails if the subfolder already
  exists. Also settable per library in the config file.
- `--dezoomify-path`: Path to the `dezoomify-rs` executable (default: `dezoomify-rs`)
- `--dezoomify-args`: Additional arguments to pass through to `dezoomify-rs`; pass them as separate CLI values
- `--pages`: Optional list of page UUIDs to download (overrides automatic page discovery)
- `--download-delay-min` / `--download-delay-max`: Minimum and maximum integer seconds before each page attempt
  (defaults: 1 and 10). A random integer is chosen within the inclusive range. Both must be nonnegative and the
  resolved minimum must not exceed the maximum. Set both to `0` to disable delays. Also settable per library.

## Configuration file

Every option can also be stored in an optional [TOML](https://toml.io) file. Without `--config`, the file
`document_retrieval.toml` in the same directory as `document_retrieval.py` is loaded if it exists (otherwise it is
silently ignored and only command-line options are used). `--config PATH` loads that file instead and fails if it
does not exist. Copy `document_retrieval.example.toml` to `document_retrieval.toml` as a starting point; the
latter is git-ignored.

```toml
documents_file = "documents.txt"
output = "output"
processes = 4
verbose = false
dezoomify_path = "dezoomify-rs"
dezoomify_args = ["--largest"]
download_delay_min = 1
download_delay_max = 10

# Library-dependent settings; the table name is the exact library_name of the library
[library.Library_DSMO]
dezoomify_args = ["--max-width", "4000"]

[library.Library_VSUP]
download_delay_min = 3
download_delay_max = 5
```

**Precedence** (highest first): command line > `[library.<library_name>]` table > top-level config keys > built-in
defaults. A list given on the command line (`--pages`, `--dezoomify-args`) *replaces* the config list; a
`--dezoomify-args` value also overrides library tables. To change a value for one run, give it on the command line;
there are no per-library command-line options. Boolean options come in pairs (`--verbose` / `--no-verbose`), so the
command line can switch a setting both on and off; when neither is given, the config value (or the default) applies.

**Keys**: top-level `documents_file`, `output`, `processes`, `verbose`, `pages`, `dezoomify_path`,
`dezoomify_args`, `allow_insecure`, `images_subfolder`, `download_delay_min`, `download_delay_max`; per-library tables
accept `dezoomify_args`, `allow_insecure`, `images_subfolder`, `download_delay_min` and `download_delay_max`.
Each CLI delay bound overrides that bound in all library tables; the other bound keeps its usual precedence.
Delays apply once before each page attempt (before the image-type lookup for Kramerius 7), not between tile requests
inside dezoomify-rs. These are per-page delays, not a global rate limit across concurrent libraries.
`BaseLibrary.process_document()` owns this pacing, including the first page and pages selected with `--pages`.
Direct calls to `page.download()` or the low-level download services attempt immediately; their callers are responsible
for pacing requests to the remote service.

**Validation** is strict: unknown keys, unknown library tables, unknown keys inside a library table and invalid
values or types (checked with the same rules as the command-line options) stop the program with an error.

**Paths** inside the config file (`documents_file`, `output`, and `dezoomify_path` when it contains a directory,
e.g. `./bin/dezoomify-rs`; a bare name such as `dezoomify-rs` is still looked up on `PATH`) are relative to the config
file's directory, while paths given on the command line are relative to the current directory. Document URLs always stay
in the `documents_file`, never in the config.

## Example input file

`documents.txt`:

```text
# one URL per line
https://www.knihovna.cz/kod_knihovny/view/uuid:a6729f13-f527-4918-a92e-83c1f5fceaf2
```

## Examples

### Basic batch download

```bash
uv run python document_retrieval.py --documents_file documents.txt
```

### Custom output directory

```bash
uv run python document_retrieval.py --documents_file documents.txt --output my_images
```

### Custom dezoomify-rs path

```bash
uv run python document_retrieval.py --documents_file documents.txt --dezoomify-path /usr/local/bin/dezoomify-rs
```

### Pass additional dezoomify-rs options

```bash
uv run python document_retrieval.py --documents_file documents.txt --dezoomify-args --largest
```

### Full command with page filtering and custom options

```bash
uv run python document_retrieval.py \
  --documents_file documents.txt \
  --output my_images \
  --dezoomify-path /usr/local/bin/dezoomify-rs \
  --dezoomify-args --largest
```

### Download specific pages only

```bash
uv run python document_retrieval.py \
  --documents_file documents.txt \
  --pages uuid:11111111-1111-1111-1111-111111111111 uuid:22222222-2222-2222-2222-222222222222
```

## Project structure

```text
.
├── document_retrieval.py          # CLI entry point
├── documents.txt                  # example input file
├── document_retrieval.example.toml # example config file
├── uv.lock                        # locked Python dependencies
├── pyproject.toml                 # project configuration
├── src/
│   ├── helper_services/           # DOM / API fetch helpers
│   ├── library_models/            # URL -> library model mapping
│   ├── servers/                   # server-specific page discovery logic
│   ├── services/                  # shared helpers such as URL parsing
│   ├── settings/                  # config file loading and settings resolution
│   └── helpers/                   # utility functions (e.g., singleton pattern)
├── test/                          # comprehensive test suite
│   ├── fixtures.py                # shared test fixtures
│   ├── conftest.py                # pytest configuration
│   ├── helper_services/           # tests for helper services
│   ├── library_models/            # tests for library models
│   ├── servers/                   # tests for server implementations
│   ├── services/                  # tests for shared services
│   └── settings/                  # tests for config file and settings
└── output/                        # default root directory for downloaded artifacts
```

## Supported sources

| Library | Server | Accepted URL prefixes | Output/config name |
|---|---|---|---|
| DSMO | Kramerius 5 | `https://www.digitalniknihovna.cz/dsmo/`, `https://digitalnistudovna.army.cz/` | `Library_DSMO` |
| VSUP (`vsup`) | Kramerius 7 | `https://www.digitalniknihovna.cz/vsup/`, `https://kramerius.umprum.cz/` | `Library_VSUP` |

Both libraries download the entire document identified in the URL path, ignoring a `?page=` selection unless
`--pages` or the TOML `pages` setting supplies explicit page UUIDs. Generated page URLs replace any existing selection.

Kramerius 7 discovers directly attached pages through the search API, ordered by `rels_ext_index.sort`, fetching
additional result batches when necessary. It reads the document's own primary MODS `titleInfo/title` and
`titleInfo/subTitle`; part title/subtitle duplicate those values for compatibility with DSMO. Missing optional
metadata stays empty. No browser fallback or recursive collection/periodical traversal is performed.

Before each Kramerius 7 page download, `/items/{pid}/info/image` selects the method. Recognized full-image MIME types
(JPEG, PNG, TIFF, JPEG 2000, WebP, GIF and BMP) download through `/items/{pid}/image`, retaining their original format.
Direct downloads preserve the source URL's file extension (including letter case) when it matches the image's MIME type;
missing or incompatible extensions use the format's default, such as `.jpg` for JPEG or `.tif` for TIFF.
For `tiles`, dezoomify-rs receives `/items/{pid}/image/zoomify/ImageProperties.xml`. This tile route is verified against
the upstream Kramerius implementation and unit-tested; a live tiled VSUP example has not yet been available.
Unsupported or missing types produce a warning containing the type and URL and count as failed pages. Failed full-image
downloads never fall back to dezoomify-rs, and partial downloads are removed. Restricted pages are attempted normally;
ordinary failures count as failed pages and processing continues.

Shared server behavior lives in `KrameriusBaseServerType`; v5 and v7 supply their own getter configurations.
Shared preprocessing, document construction and page URL handling live under `src/library_models/kramerius/`.
Additional repositories can be added by registering another library model in
`src/library_models/factories/library_factory.py`.

Library models own installation-specific REST API base URLs: DSMO defines its endpoint in
`DSMOLibrary.BASE_LIBRARY_API_URL` and VSUP defines its v7 endpoint in `VSUPLibrary.BASE_LIBRARY_API_URL`, exposed through
`base_api_url`. Kramerius server types own the version-specific query configuration and
retrieval logic. When preprocessing, the library passes its endpoint into the server. Direct callers must also supply
the required keyword-only argument:

```python
server = Kramerius5ServerType(base_api_url=library.base_api_url, allow_insecure=False)
```

This is an internal library definition, not a CLI or TOML setting.

## Testing

The project includes a comprehensive test suite using pytest. To run the tests:

```bash
# Activate the virtual environment
source .venv/bin/activate

# Run all tests
pytest

# Run tests with verbose output
pytest -v

# Run specific test file
pytest test/test_document_retrieval.py

# Run tests with coverage
pytest --cov=src --cov=test
```

### Test structure

- `test/fixtures.py` - Shared fixtures for document retrieval tests
- `test/helper_services/` - Tests for DOM/API fetch helpers
- `test/library_models/` - Tests for library model implementations
- `test/servers/` - Tests for server-specific discovery logic
- `test/services/` - Tests for shared services
- `test/settings/` - Tests for config file loading and settings resolution
- `test/test_document_retrieval.py` - Tests for the main CLI entry point

### Test naming convention

All test functions must follow this format:

```
test_{method_name}_{should|should_not}_{what_is_being_checked}
```

**Examples:**

- `test_output_base_should_truncate_filename_to_64_chars`
- `test_get_document_pages_should_retry_with_next_method_on_failure`
- `test_init_should_raise_type_error_when_instantiated_directly`

This convention applies to all new tests and ensures consistency across the test suite.

## Performance considerations

- **Multiprocessing**: Document preprocessing uses a process pool sized by `--processes` (default: processor core count).
- **Download concurrency**: After preprocessing, each nonempty logical library runs in its own thread. Documents and
  pages within a library remain sequential; delays in one library do not block another. All libraries can download
  concurrently, with no global download limit. This can run multiple dezoomify-rs processes at once. Live progress
  messages may interleave, while the final failure summary retains the original library/document order.
- **Memory usage**: Each document is pre-processed independently to minimize wait time for Selenium and page download

## Known issues

On macOS and Windows, certificate verification failures reported by `dezoomify-rs` may not be recognized. In that case,
the full error output is shown instead of a concise warning, and it may not suggest `--allow-insecure`. Certificate
validation remains enabled; contact the server owner to fix the certificate, or use `--allow-insecure` only if you trust
the server and accept the [security risk](#arguments).
