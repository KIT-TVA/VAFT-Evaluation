"""
Shared code of the evaluation scripts: loading UPPAAL results and sample sets, file naming conventions,
writing tables, command line helpers and the console summary every script prints at the end.
"""
import argparse
import decimal
import os
import pathlib
import re
from typing import Dict, Iterable, Iterator, List, NamedTuple, Optional, Tuple, TypeVar

import pandas

SAMPLE_TYPE = 'random'


# ---------------------------------------------------------------------------------------------------------------------
# UPPAAL results
#
# Log format of the Java tool: settings as "# key=value" lines, then tab separated columns with one row per
# query of an UPPAAL project. The "# finished" lines at the end are only written if the run completed.
#     # vaft_log_format=1
#     # type=SAMPLING
#     # alpha=0.0005
#     uppaal_project  time_ms  features  query  runs_successful  runs_total  probability_lower  ...
#     BreakIn_random_1.xml  44  BreakIn,Door,FrontDoor  Pr[t<=1000](<>top_event.Goal)  8  1000  0.003  ...
#     # finished=2026-12-01T11:30:00
# ---------------------------------------------------------------------------------------------------------------------

LOG_FORMAT_KEY = 'vaft_log_format'
LOG_COLUMNS = ['uppaal_project', 'time_ms', 'features', 'query', 'runs_successful', 'runs_total',
               'probability_lower', 'probability_upper', 'confidence', 'histogram_start', 'histogram_stop', 'mean',
               'histogram_steps', 'histogram_counts']
# Written after the rows, only when the run finished
FOOTER_KEYS = ('finished', 'uppaal_projects')


class Log(NamedTuple):
    """A loaded log: the settings of the run and one data set per configuration."""
    settings: Dict[str, str]
    data_sets: List[dict]

    @property
    def complete(self) -> bool:
        """True if the run finished, False if it was aborted."""
        return 'finished' in self.settings


def probability_interval(lower: str, upper: str) -> Tuple[decimal.Decimal, decimal.Decimal]:
    """Lower and upper bound of a probability interval -> (middle point, half span)."""
    lower, upper = decimal.Decimal(lower.strip()), decimal.Decimal(upper.strip())
    half_span = (upper - lower) / 2
    return lower + half_span, half_span


def query_target(formula: str) -> str:
    """'Pr[t<=1000](<>top_event.Goal)' -> 'top_event'."""
    return formula[formula.find('(<>') + 3:formula.find('.')]


def make_query(formula, runs_success, runs_total, lower, upper, confidence,
               histogram_start=None, histogram_stop=None, mean=None, steps=None, counts=None) -> dict:
    """
    One query result: 'query' is the automaton of the query (e.g. top_event), 'formula' the whole query.
    The histogram is only filled if at least one run was successful.
    """
    parsed = {
        'query': query_target(formula),
        'formula': formula,
        'probability': probability_interval(lower, upper),
        'probability_bounds': (decimal.Decimal(lower.strip()), decimal.Decimal(upper.strip())),
        'runs_success': decimal.Decimal(runs_success),
        'runs_total': decimal.Decimal(runs_total),
        'CI': confidence,
        'histogram': {}
    }
    if parsed['runs_success'] > 0 and counts:
        parsed['histogram'] = {
            'mean': decimal.Decimal(mean),
            'histogram_steps': decimal.Decimal(steps),
            'histogram_bounds': [decimal.Decimal(histogram_start), decimal.Decimal(histogram_stop)],
            'histogram_data': [decimal.Decimal(score) for score in counts.split()]
        }
    return parsed


def new_data_set(name: str, tree_type: str, time: decimal.Decimal, features: List[str]) -> dict:
    """
    One configuration. top_probability is (middle point, half span) of the top_event query, or -1 if there is none.
    features is [''] if the log has no feature lists (comparison logs), like a configuration without features.
    """
    return {'name': name, 'type': tree_type, 'time': time, 'top_probability': -1, 'features': features, 'data': []}


def add_query(data_set: dict, query: dict) -> None:
    if query['query'] == 'top_event' and data_set['top_probability'] == -1:
        data_set['top_probability'] = query['probability']
    data_set['data'].append(query)


def load_log(from_path, tree_type: str = 'tree_type') -> Log:
    """Loads a log. Stops the script with a message if the file is not a log of the Java tool."""
    with open(from_path, 'r', encoding='utf-8') as f:
        first_line = f.readline().strip()
    if not (first_line.startswith('#') and LOG_FORMAT_KEY in first_line):
        raise SystemExit(f'[!] {from_path} is not a log of the Java tool: the first line has to be '
                         f'"# {LOG_FORMAT_KEY}=...", found "{first_line[:60]}"')
    return _read_log(from_path, tree_type)


def load_data_set(from_path, tree_type):
    """The configurations of a log, see new_data_set and make_query."""
    return load_log(from_path, tree_type).data_sets


def _read_log(from_path, tree_type) -> Log:
    settings: Dict[str, str] = {}
    data_sets: List[dict] = []
    columns = None
    with open(from_path, 'r', encoding='utf-8') as f:
        for number, line in enumerate(f, start=1):
            line = line.rstrip('\r\n')
            if not line.strip():
                continue
            if line.startswith('#'):
                key, _, value = line[1:].strip().partition('=')
                settings[key.strip()] = value.strip()
                continue
            cells = line.split('\t')
            if columns is None:
                columns = cells
                missing = [column for column in LOG_COLUMNS if column not in columns]
                if missing:
                    raise ValueError(f'{from_path}: columns missing in the log: {", ".join(missing)}')
                continue
            if len(cells) != len(columns):
                raise ValueError(f'{from_path}, line {number}: {len(cells)} cells, expected {len(columns)}')
            row = dict(zip(columns, cells))

            if not data_sets or data_sets[-1]['name'] != row['uppaal_project']:
                # ''.split(',') == ['']: a configuration without features
                features = row['features'].split(',')
                data_sets.append(new_data_set(row['uppaal_project'], tree_type, decimal.Decimal(row['time_ms']),
                                              features))
            if row['query']:
                add_query(data_sets[-1], make_query(
                    row['query'], row['runs_successful'], row['runs_total'], row['probability_lower'],
                    row['probability_upper'], row['confidence'], row['histogram_start'] or None,
                    row['histogram_stop'] or None, row['mean'] or None, row['histogram_steps'] or None,
                    row['histogram_counts'] or None))
    if columns is None:
        raise ValueError(f'{from_path}: no column names found')
    return Log(settings, data_sets)


def write_log(path, settings: Dict[str, object], data_sets: List[dict]) -> None:
    """Writes data sets as a log (settings first, vaft_log_format is added)."""
    def cell(value) -> str:
        text = '' if value is None else str(value)
        return ' '.join(text.split('\t')).replace('\n', ' ').replace('\r', ' ').strip()

    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(f'# {LOG_FORMAT_KEY}=1\n')
        for key, value in settings.items():
            if key != LOG_FORMAT_KEY and key not in FOOTER_KEYS:
                f.write(f'# {key}={cell(value)}\n')
        f.write('\t'.join(LOG_COLUMNS) + '\n')
        for data_set in data_sets:
            start = [data_set['name'], data_set['time'], ','.join(data_set['features'])]
            if not data_set['data']:
                f.write('\t'.join(map(cell, start + [''] * (len(LOG_COLUMNS) - 3))) + '\n')
            for query in data_set['data']:
                histogram = query['histogram']
                bounds = histogram.get('histogram_bounds', [None, None])
                f.write('\t'.join(map(cell, start + [
                    query['formula'], query['runs_success'], query['runs_total'],
                    query['probability_bounds'][0], query['probability_bounds'][1], query['CI'],
                    bounds[0], bounds[1], histogram.get('mean'), histogram.get('histogram_steps'),
                    ' '.join(map(str, histogram['histogram_data'])) if histogram else None])) + '\n')
        for key in FOOTER_KEYS:
            if key in settings:
                f.write(f'# {key}={cell(settings[key])}\n')


def converted_settings(source_path, settings: Dict[str, str], extra: Optional[Dict[str, object]] = None) \
        -> Dict[str, object]:
    """
    Settings for a log written from another file: the given settings, where it was converted from and the extra
    settings. The end marker ('finished', number of UPPAAL projects) is kept, write_log writes it at the end.
    """
    converted: Dict[str, object] = {key: value for key, value in settings.items() if key != LOG_FORMAT_KEY}
    converted['converted_from'] = pathlib.Path(source_path).name
    converted.update(extra or {})
    return converted


def check_results_log(path, log: Log, project: str, summary: 'Summary') -> None:
    """Notes (and prints) problems of a results log for ex2: aborted run, comparison log, other project."""
    problems = []
    if not log.complete:
        problems.append(f'{path}: the run did not finish, the log is incomplete')
    if log.settings.get('type') == 'COMPARISON' and 'features_from' not in log.settings:
        problems.append(f'{path} is a comparison log, ex2 expects a sampling log with feature lists')
    if 'project' in log.settings and log.settings['project'] != project:
        problems.append(f'{path} is a log of project {log.settings["project"]}, not {project}')
    for problem in problems:
        print(f'[!] {problem}')
        summary.note(f'[!] {problem}')


def describe_settings(log: Log, keys=('type', 'trees', 'project', 'alpha', 'epsilon', 'uppaal_seed', 'seed',
                                      'configurations_source', 'time_bound')) -> str:
    """Short description of a log for the console summary."""
    parts = [f'{key}={log.settings[key]}' for key in keys if key in log.settings]
    if not log.complete:
        parts.append('INCOMPLETE: the run did not finish')
    return ', '.join(parts)


def decimal_to_time(decimal_milliseconds: decimal.Decimal) -> str:
    milliseconds = float(decimal_milliseconds)
    return (f'{int(milliseconds // 3600000):02d}:{int((milliseconds % 3600000) // 60000):02d}:'
            f'{int(milliseconds % 60000 // 1000):02d}.{int(decimal_milliseconds % 1000)}')


# ---------------------------------------------------------------------------------------------------------------------
# Sample sets
# ---------------------------------------------------------------------------------------------------------------------

def load_config_sets(from_path: pathlib.Path) -> List[Tuple[str, List[List[str]]]]:
    """All sample set files of a folder: (file name, list of configurations, each a sorted feature list)."""
    config_sets = []
    for config_name in sorted(os.listdir(from_path)):
        with open(pathlib.Path(from_path, config_name), 'r') as f:
            config_set = [sorted(line.strip().split(',')) for line in f]
        config_sets.append((config_name, config_set))
    return config_sets


def filter_data_set_for_sample_configs(data_sets, config_set):
    """The data sets (configurations) that are part of a sample."""
    if len(config_set) == 0:
        return []
    return [data_set for data_set in data_sets if sorted(data_set['features']) in config_set]


def parse_sample_set_name(config_name: str) -> Tuple[str, str]:
    """'<anything>-<sample size>-<sample id>.<ext>' -> (sample size, sample id), e.g. ('N10', '3')."""
    parts = config_name.split('-')
    if len(parts) < 3:
        raise ValueError(f'Unexpected sample set file name "{config_name}", '
                         f'expected <name>-<sample size>-<sample id>.<extension>')
    return parts[1], parts[2].split('.')[0]


def sample_size_key(text: str) -> int:
    """Sort key: the number in a sample size or sample id (N20 < N100)."""
    return int(re.sub(r'\D', '', str(text)) or 0)


# ---------------------------------------------------------------------------------------------------------------------
# File names
# ---------------------------------------------------------------------------------------------------------------------

def all_configurations_impacts_file_name(project: str) -> str:
    return f'{project}-all-configurations_impacts.tsv'


def sample_impacts_file_name(project: str, sample_size: str, sample_id: str) -> str:
    return f'{project}-{sample_size}-{sample_id}_impacts.tsv'


def project_table_file_name(project: str, table: str) -> str:
    """Per-project result table, e.g. table='impact_deviation_aggregated' -> '<Project>-random-impact_deviation_aggregated.tsv'."""
    return f'{project}-{SAMPLE_TYPE}-{table}.tsv'


def all_systems_table_file_name(table: str) -> str:
    return f'all_systems-{SAMPLE_TYPE}-{table}.tsv'


def sample_impacts_pattern(project: str, sample_size: str) -> re.Pattern:
    """Matches sample_impacts_file_name of one sample size; the group 'sample_id' holds the sample id."""
    return re.compile(rf'{re.escape(project)}-{re.escape(sample_size)}-(?P<sample_id>.+)_impacts\.tsv')


# ---------------------------------------------------------------------------------------------------------------------
# Output and console summary
# ---------------------------------------------------------------------------------------------------------------------

T = TypeVar('T')


def progress(items: Iterable[T], total: int, label: str, width: int = 30) -> Iterator[T]:
    """Yields the items and redraws a text progress bar on one console line after each of them."""
    if total == 0:
        print(f'{label}: nothing to do')
        return
    for done, item in enumerate(items, start=1):
        yield item
        filled = width * done // total
        print(f'\r{label} [{"#" * filled}{"." * (width - filled)}] {done}/{total}', end='', flush=True)
    print()


class Summary:
    """Collects what a script read, wrote and noticed, and prints it at the end."""

    def __init__(self, script: str):
        self.script = script
        self.inputs: List[str] = []
        self.outputs: List[str] = []
        self.notes: List[str] = []

    def read(self, path) -> None:
        self.inputs.append(str(path))

    def wrote(self, path) -> None:
        self.outputs.append(str(path))

    def note(self, text: str) -> None:
        self.notes.append(text)

    def print(self) -> None:
        print(f'\n===== Summary: {self.script} =====')
        for title, entries in (('Read', self.inputs), ('Wrote', self.outputs), ('Notes', self.notes)):
            print(f'{title} ({len(entries)}):')
            for entry in entries:
                print(f'  {entry}')


def write_tsv(dataframe: pandas.DataFrame, path: pathlib.Path, summary: Optional[Summary] = None) -> None:
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    dataframe.to_csv(path, sep='\t', index=False)
    if summary is not None:
        summary.wrote(path)


def existing_file(text: str) -> pathlib.Path:
    path = pathlib.Path(text)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f'file not found: {text}')
    return path


def existing_dir(text: str) -> pathlib.Path:
    path = pathlib.Path(text)
    if not path.is_dir():
        raise argparse.ArgumentTypeError(f'folder not found: {text}')
    return path
