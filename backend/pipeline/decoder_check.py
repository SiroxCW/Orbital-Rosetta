"""Step 6: compiles decoder.ksy and runs it on every message.

The decoder passes only when, for every message, it gives exactly the values
in decoded.csv: the same value where a field was decoded, and no value where
decoded.csv has none. Compiling alone proves nothing.
"""

import csv
import importlib.util
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import kaitaistruct

from backend.pipeline.decoded import as_text
from backend.pipeline.framing import Parsed
from backend.pipeline.ksy import TypeLayout

COMPILER = "kaitai-struct-compiler"
COMPILER_TIMEOUT_SECONDS = 120
PASSED, FAILED, NOT_TESTED = "passed", "failed", "not tested"


@dataclass(frozen=True)
class DecoderTest:
    state: str
    # What happened, in plain sentences, for the report and the log.
    summary: str


@dataclass(frozen=True)
class Comparison:
    messages: int
    # Messages in which the decoder found at least one field.
    decoded_messages: int
    values: int
    differing: int


def run_compiler(arguments: list[str]) -> subprocess.CompletedProcess[str] | None:
    """None when the compiler did not finish in time."""
    try:
        return subprocess.run(
            arguments, capture_output=True, text=True, timeout=COMPILER_TIMEOUT_SECONDS, check=False
        )
    except subprocess.TimeoutExpired:
        return None


def compiler_version(compiler: str) -> str:
    done = run_compiler([compiler, "--version"])
    lines = done.stdout.strip().splitlines() if done is not None else []
    return lines[-1] if lines else f"{COMPILER} (version not reported)"


def compile_to_python(compiler: str, ksy_path: Path, folder: Path, module: str) -> str | None:
    """Compiles the decoder into `folder`. Returns None when it worked, else what went wrong."""
    done = run_compiler([compiler, "--target", "python", "--outdir", str(folder), str(ksy_path)])
    if done is None:
        return f"the compiler did not finish within {COMPILER_TIMEOUT_SECONDS} seconds"
    if done.returncode == 0 and (folder / f"{module}.py").exists():
        return None
    complaints = [line for line in (done.stdout + done.stderr).splitlines() if ksy_path.name in line]
    return complaints[0].strip() if complaints else f"the compiler ended with exit code {done.returncode}"


def load_parser(module_path: Path) -> type[kaitaistruct.KaitaiStruct]:
    """The class that the compiler made for the top level of the decoder file."""
    spec = importlib.util.spec_from_file_location(module_path.stem, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{module_path.name} cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, "".join(part.capitalize() for part in module_path.stem.split("_")))


def decoded_by(parser: type[kaitaistruct.KaitaiStruct], raw: bytes, layouts: list[TypeLayout]) -> dict[str, str]:
    """Column -> value, as written in decoded.csv, for the fields the compiled decoder finds in one message."""
    cells: dict[str, str] = {}
    try:
        payload = parser.from_bytes(raw).payload
        for layout in layouts:
            body = getattr(payload, layout.label)
            if body is not None:
                cells.update({column.column: as_text(getattr(body, column.column)) for column in layout.columns})
    except (EOFError, kaitaistruct.KaitaiStructError):
        # Not a message this decoder reads, for example text without a radio header. It then has
        # to be a message without decoded values, and the comparison checks exactly that.
        return {}
    return cells


def expected_cells(decoded_path: Path, columns: list[str]) -> dict[int, dict[str, str]]:
    """Row in frames.csv -> the filled cells of the field columns in decoded.csv."""
    with decoded_path.open(encoding="utf-8", newline="") as file:
        return {
            int(row["frame_row"]): {column: row[column] for column in columns if row[column]}
            for row in csv.DictReader(file)
        }


def compare(
    parser: type[kaitaistruct.KaitaiStruct], parsed: list[Parsed], layouts: list[TypeLayout], decoded_path: Path
) -> Comparison:
    columns = [column.column for layout in layouts for column in layout.columns]
    expected = expected_cells(decoded_path, columns)
    decoded_messages = values = differing = 0
    for item in parsed:
        got = decoded_by(parser, item.message.raw, layouts)
        wanted = expected.get(item.message.row, {})
        decoded_messages += bool(got)
        values += len(wanted)
        differing += sum(got.get(column) != wanted.get(column) for column in got.keys() | wanted.keys())
    return Comparison(len(parsed), decoded_messages, values, differing)


def verdict(found: Comparison, version: str) -> DecoderTest:
    start = f"decoder.ksy compiled with {version} and was run on all {found.messages} messages."
    if found.differing:
        return DecoderTest(
            FAILED,
            f"{start} {found.differing} values differ from decoded.csv, which holds {found.values} values. "
            "The decoder failed its test and the file was removed.",
        )
    return DecoderTest(
        PASSED,
        f"{start} It gave the same {found.values} values as decoded.csv, in {found.decoded_messages} messages, "
        f"and no value in the other {found.messages - found.decoded_messages} messages.",
    )


def check_decoder(
    ksy_path: Path, module: str, decoded_path: Path, parsed: list[Parsed], layouts: list[TypeLayout]
) -> DecoderTest:
    """Compiles the decoder file and compares what it decodes with decoded.csv, message by message.

    `module` is the `id` in the decoder file. The compiler names its output after it.
    """
    compiler = shutil.which(COMPILER)
    if compiler is None:
        return DecoderTest(
            NOT_TESTED,
            f"decoder.ksy was written, but the decoder was not tested: the Kaitai Struct compiler ({COMPILER}) "
            "is not installed on this machine. Use the file with care.",
        )
    version = compiler_version(compiler)
    # Inside the results folder, so that nothing is written elsewhere. Removed when the test ends.
    with tempfile.TemporaryDirectory(dir=ksy_path.parent, prefix=".decoder-test-") as folder:
        complaint = compile_to_python(compiler, ksy_path, Path(folder), module)
        if complaint is not None:
            return DecoderTest(
                FAILED, f"decoder.ksy did not compile with {version}: {complaint}. The file was removed."
            )
        parser = load_parser(Path(folder) / f"{module}.py")
        return verdict(compare(parser, parsed, layouts, decoded_path), version)
