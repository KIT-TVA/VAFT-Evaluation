"""
Shared steps of rq1.py and rq2.py. Only uses the Python standard library, so it runs before the virtual
environment of the scripts folder exists. Works on Windows, Linux and macOS.

Steps: check Python and Java, set up scripts/.venv, build the jar in sampling/, download UPPAAL into uppaal/,
run the jar and the evaluation scripts.
"""
import argparse
import datetime
import hashlib
import os
import pathlib
import platform
import re
import shutil
import stat
import subprocess
import sys
import urllib.request
import zipfile
from typing import Dict, List, Optional, Sequence

ROOT = pathlib.Path(__file__).resolve().parent.parent
SAMPLING_DIR = ROOT / 'sampling'
SCRIPTS_DIR = ROOT / 'scripts'
DATA_DIR = ROOT / 'data'
VENV_DIR = SCRIPTS_DIR / '.venv'
JAR = SAMPLING_DIR / 'build' / 'libs' / 'vaft-evaluation.jar'
FEATURE_MODELS = SAMPLING_DIR / 'resources' / 'feature_models'
SAMPLE_VAFTS = SAMPLING_DIR / 'resources' / 'SampleVAFTs'
UPPAAL_DIR = ROOT / 'uppaal'

MIN_PYTHON = (3, 9)
MIN_JAVA = 21
UPPAAL_VERSION = '5.0.0'
UPPAAL_DOWNLOADS = {
    # platform.system() -> archive of UPPAAL 5.0.0 (https://uppaal.org/downloads/)
    'Windows': 'https://download.uppaal.org/uppaal-5.0/uppaal-5.0.0/uppaal-5.0.0-win64.zip',
    'Linux': 'https://download.uppaal.org/uppaal-5.0/uppaal-5.0.0/uppaal-5.0.0-linux64.zip',
    'Darwin': 'https://download.uppaal.org/uppaal-5.0/uppaal-5.0.0/UPPAAL-5.0.0-app.zip',
}
KEY_ENVIRONMENT_VARIABLE = 'UPPAAL_KEY'
IS_WINDOWS = platform.system() == 'Windows'


class PipelineError(Exception):
    """A step failed; the message says what to do."""


# ---------------------------------------------------------------------------------------------------------------------
# Output and processes
# ---------------------------------------------------------------------------------------------------------------------

def step(text: str) -> None:
    print(f'\n=== {text} ===', flush=True)


def info(text: str) -> None:
    print(f'[*] {text}', flush=True)


def run(command: Sequence, cwd: Optional[pathlib.Path] = None, env: Optional[Dict[str, str]] = None,
        hide: Sequence[str] = ()) -> None:
    """Runs a command and stops the pipeline if it fails. Values in hide (e.g. the license key) are not printed."""
    command = [str(part) for part in command]
    shown = ' '.join('***' if part in hide else (f'"{part}"' if ' ' in part else part) for part in command)
    info(f'Running: {shown}')
    result = subprocess.run(command, cwd=str(cwd) if cwd else None, env=env)
    if result.returncode != 0:
        raise PipelineError(f'Command failed with exit code {result.returncode}: {shown}')


def output_of(command: Sequence) -> str:
    """stdout and stderr of a command (for version checks); empty if it cannot be started."""
    try:
        result = subprocess.run([str(part) for part in command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, timeout=120)
        return result.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ''


def timestamp() -> str:
    return datetime.datetime.now().strftime('%Y-%m-%d-%H%M%S')


def display(path: pathlib.Path) -> str:
    """Path relative to the project folder if possible, for messages."""
    try:
        return str(path.absolute().relative_to(ROOT))
    except ValueError:
        return str(path)


# ---------------------------------------------------------------------------------------------------------------------
# Command line options shared by rq1.py and rq2.py
# ---------------------------------------------------------------------------------------------------------------------

def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('--key', default=os.environ.get(KEY_ENVIRONMENT_VARIABLE),
                        help=f'UPPAAL license key, passed to the jar (default: environment variable '
                             f'{KEY_ENVIRONMENT_VARIABLE})')
    parser.add_argument('--uppaal-bin', type=pathlib.Path,
                        help='bin folder of an existing UPPAAL installation (default: download UPPAAL '
                             f'{UPPAAL_VERSION} into {display(UPPAAL_DIR)}/)')
    parser.add_argument('--uppaal-archive',
                        help='URL or local path of the UPPAAL zip archive to install instead of the default download')
    parser.add_argument('--threads', type=int, help='parallel UPPAAL runs (default of the jar: cores - 4)')
    parser.add_argument('--alpha', help='verifyta --alpha (default of the jar)')
    parser.add_argument('--epsilon', help='verifyta --epsilon (default of the jar)')
    parser.add_argument('--skip-build', action='store_true',
                        help=f'use the existing {display(JAR)} instead of building it')
    parser.add_argument('--show-plots', action='store_true',
                        help='let the scripts open plot windows (default: plots are only saved)')


def require_key(args) -> str:
    if not args.key:
        raise PipelineError(f'No UPPAAL license key: use --key <key> or set the environment variable '
                            f'{KEY_ENVIRONMENT_VARIABLE}. Academic keys: https://uppaal.veriaal.dk/academic.html')
    return args.key


def jar_options(args) -> List[str]:
    options = []
    if args.threads:
        options += ['-j', str(args.threads)]
    if args.alpha:
        options += ['--alpha', args.alpha]
    if args.epsilon:
        options += ['--epsilon', args.epsilon]
    return options


# ---------------------------------------------------------------------------------------------------------------------
# Python and the virtual environment of the scripts folder
# ---------------------------------------------------------------------------------------------------------------------

def check_python() -> None:
    if sys.version_info < MIN_PYTHON:
        raise PipelineError(f'Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer is needed, this is '
                            f'{platform.python_version()} ({sys.executable})')


def venv_python() -> pathlib.Path:
    return VENV_DIR / ('Scripts/python.exe' if IS_WINDOWS else 'bin/python')


def setup_venv() -> pathlib.Path:
    """Creates scripts/.venv if needed and installs requirements.txt when it changed. Returns its Python."""
    step('Python environment (scripts/.venv)')
    check_python()
    python = venv_python()
    if VENV_DIR.exists() and not working_python(python):
        # e.g. created on another operating system or with a Python that was uninstalled since
        info(f'{display(VENV_DIR)} cannot be used here, creating it again')
        shutil.rmtree(VENV_DIR)
    if not VENV_DIR.exists():
        info(f'Creating {display(VENV_DIR)} with Python {platform.python_version()}')
        run([sys.executable, '-m', 'venv', VENV_DIR])

    requirements = SCRIPTS_DIR / 'requirements.txt'
    marker = VENV_DIR / '.requirements.sha256'
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    if marker.exists() and marker.read_text().strip() == digest:
        info('Requirements already installed')
    else:
        run([python, '-m', 'pip', 'install', '--upgrade', 'pip'])
        run([python, '-m', 'pip', 'install', '-r', requirements])
        marker.write_text(digest)
    return python


def working_python(python: pathlib.Path) -> bool:
    return python.exists() and 'ok' in output_of([python, '-c', 'print("ok")'])


def run_script(python: pathlib.Path, script: str, arguments: Sequence, show_plots: bool = False) -> None:
    """Runs a script of the scripts folder with the Python of the virtual environment."""
    env = dict(os.environ)
    if not show_plots:
        env['MPLBACKEND'] = 'Agg'  # plots are saved to files, no windows that block the pipeline
    run([python, SCRIPTS_DIR / script, *arguments], cwd=SCRIPTS_DIR, env=env)


# ---------------------------------------------------------------------------------------------------------------------
# Java and the jar
# ---------------------------------------------------------------------------------------------------------------------

class Java:
    def __init__(self, home: Optional[pathlib.Path], java: pathlib.Path, javac: Optional[pathlib.Path]):
        self.home, self.java, self.javac = home, java, javac


def find_java() -> Java:
    """The JDK of JAVA_HOME, otherwise java and javac on the PATH. Needs Java 21 or newer."""
    step('Java')
    executable = 'java.exe' if IS_WINDOWS else 'java'
    compiler = 'javac.exe' if IS_WINDOWS else 'javac'
    home = os.environ.get('JAVA_HOME')
    if home and (pathlib.Path(home) / 'bin' / executable).exists():
        java_home = pathlib.Path(home)
        java, javac = java_home / 'bin' / executable, java_home / 'bin' / compiler
        javac = javac if javac.exists() else None
        info(f'Using JAVA_HOME {java_home}')
    else:
        found = shutil.which('java')
        if not found:
            raise PipelineError(f'Java not found. Install a JDK {MIN_JAVA} or newer (e.g. https://adoptium.net) '
                                f'and put it on the PATH or set JAVA_HOME.')
        java = pathlib.Path(found)
        found_javac = shutil.which('javac')
        javac = pathlib.Path(found_javac) if found_javac else None
        java_home = None
        info(f'Using {java}')

    version_text = output_of([java, '-version'])
    match = re.search(r'version "(\d+)(?:\.(\d+))?', version_text)
    if not match:
        raise PipelineError(f'Could not read the Java version of {java}:\n{version_text}')
    major = int(match.group(1)) if match.group(1) != '1' else int(match.group(2) or 0)
    if major < MIN_JAVA:
        raise PipelineError(f'Java {MIN_JAVA} or newer is needed, {java} is Java {major}. Install a newer JDK '
                            f'(e.g. https://adoptium.net) and set JAVA_HOME to it.')
    info(f'Java {major}')
    return Java(java_home, java, javac)


def build_jar(java: Java, skip: bool = False) -> pathlib.Path:
    """Builds sampling/build/libs/vaft-evaluation.jar with the Gradle wrapper."""
    step('Jar (sampling/)')
    if skip:
        if not JAR.exists():
            raise PipelineError(f'--skip-build, but {display(JAR)} does not exist')
        info(f'Using the existing {display(JAR)}')
        return JAR
    if java.javac is None:
        raise PipelineError('Building the jar needs a JDK (javac), only a Java runtime was found. Install a JDK '
                            f'{MIN_JAVA} or newer and set JAVA_HOME to it.')

    env = dict(os.environ)
    if java.home:
        env['JAVA_HOME'] = str(java.home)
    if IS_WINDOWS:
        command = ['cmd', '/c', SAMPLING_DIR / 'gradlew.bat']
    else:
        command = ['sh', SAMPLING_DIR / 'gradlew']  # works even if gradlew lost its executable bit
    run([*command, 'shadowJar', '--console=plain'], cwd=SAMPLING_DIR, env=env)
    if not JAR.exists():
        raise PipelineError(f'The build finished, but {display(JAR)} was not created')
    info(f'Built {display(JAR)}')
    return JAR


def run_jar(java: Java, arguments: Sequence, key: Optional[str] = None, main_class: Optional[str] = None) -> None:
    """Runs the jar (java -jar) or another main class of it."""
    command = [java.java, '-cp', JAR, main_class] if main_class else [java.java, '-jar', JAR]
    run([*command, *arguments], cwd=ROOT, hide=[key] if key else [])


# ---------------------------------------------------------------------------------------------------------------------
# UPPAAL
# ---------------------------------------------------------------------------------------------------------------------

def setup_uppaal(uppaal_bin: Optional[pathlib.Path], archive: Optional[str]) -> pathlib.Path:
    """The bin folder of UPPAAL (containing verifyta). Downloads and extracts UPPAAL into uppaal/ if needed."""
    step('UPPAAL')
    if uppaal_bin:
        verifyta = find_verifyta(uppaal_bin, recursive=False)
        if not verifyta:
            raise PipelineError(f'No verifyta in {uppaal_bin} (--uppaal-bin has to be the bin folder of UPPAAL)')
        info(f'Using {verifyta}')
        return check_verifyta(verifyta)

    verifyta = find_verifyta(UPPAAL_DIR, recursive=True) if UPPAAL_DIR.exists() else None
    if verifyta:
        info(f'Using {display(verifyta)}')
        return check_verifyta(verifyta)

    system = platform.system()
    source = archive or UPPAAL_DOWNLOADS.get(system)
    if not source:
        raise PipelineError(f'No UPPAAL download known for {system}; install UPPAAL and use --uppaal-bin')
    if platform.machine().lower() not in ('x86_64', 'amd64', 'arm64', 'aarch64'):
        info(f'Warning: UPPAAL is built for x86_64 (and arm64 on macOS), this machine is {platform.machine()}')

    UPPAAL_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = UPPAAL_DIR / 'download.zip'
    if re.match(r'^https?://', source):
        info(f'Downloading {source} (academic use only, see https://uppaal.org/downloads/)')
        try:
            with urllib.request.urlopen(source, timeout=120) as response, open(zip_path, 'wb') as file:
                shutil.copyfileobj(response, file)
        except OSError as error:
            raise PipelineError(f'Download of {source} failed: {error}. Download UPPAAL {UPPAAL_VERSION} yourself '
                                f'and use --uppaal-archive <zip> or --uppaal-bin <bin folder>.')
    else:
        shutil.copyfile(source, zip_path)

    info(f'Extracting into {display(UPPAAL_DIR)}')
    extract(zip_path, UPPAAL_DIR)
    zip_path.unlink()
    verifyta = find_verifyta(UPPAAL_DIR, recursive=True)
    if not verifyta:
        raise PipelineError(f'No verifyta found in the extracted archive in {display(UPPAAL_DIR)}')
    info(f'Installed {display(verifyta)}')
    return check_verifyta(verifyta)


def find_verifyta(folder: pathlib.Path, recursive: bool) -> Optional[pathlib.Path]:
    name = 'verifyta.exe' if IS_WINDOWS else 'verifyta'
    candidates = sorted(folder.rglob(name), key=lambda path: len(path.parts)) if recursive else [folder / name]
    candidates = [candidate for candidate in candidates if candidate.is_file()]
    # Prefer the one in a bin folder (the layout of the Windows and Linux archives)
    in_bin = [candidate for candidate in candidates if candidate.parent.name == 'bin']
    return (in_bin or candidates or [None])[0]


def check_verifyta(verifyta: pathlib.Path) -> pathlib.Path:
    """Checks that verifyta starts on this machine; returns its bin folder."""
    if not IS_WINDOWS and not os.access(verifyta, os.X_OK):
        verifyta.chmod(verifyta.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    text = output_of([verifyta, '--version'])
    if not text.strip():
        raise PipelineError(f'{verifyta} does not start on this machine')
    info(f'verifyta: {text.strip().splitlines()[0]}')
    return verifyta.parent


def extract(zip_path: pathlib.Path, target: pathlib.Path) -> None:
    """Extracts a zip archive and keeps the Unix permissions and symbolic links (zipfile drops both)."""
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            destination = (target / member.filename).resolve()
            if not str(destination).startswith(str(target.resolve())):
                raise PipelineError(f'Unsafe path in the archive: {member.filename}')
            mode = member.external_attr >> 16
            if member.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
            elif stat.S_ISLNK(mode) and not IS_WINDOWS:
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.is_symlink() or destination.exists():
                    destination.unlink()
                os.symlink(archive.read(member).decode('utf-8'), destination)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, open(destination, 'wb') as file:
                    shutil.copyfileobj(source, file)
                if mode and not IS_WINDOWS:
                    destination.chmod(stat.S_IMODE(mode))


# ---------------------------------------------------------------------------------------------------------------------
# Running a pipeline
# ---------------------------------------------------------------------------------------------------------------------

def main(run_pipeline, parser: argparse.ArgumentParser, argv=None) -> None:
    """Parses the arguments, runs the pipeline and turns failures into a short message and exit code 1."""
    args = parser.parse_args(argv)
    try:
        run_pipeline(args)
    except PipelineError as error:
        print(f'\n[!] {error}', file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print('\n[!] Interrupted', file=sys.stderr)
        sys.exit(130)


def newest(folder: pathlib.Path, pattern: str) -> pathlib.Path:
    files = sorted(folder.glob(pattern), key=lambda path: path.stat().st_mtime)
    if not files:
        raise PipelineError(f'No {pattern} in {display(folder)}')
    return files[-1]
