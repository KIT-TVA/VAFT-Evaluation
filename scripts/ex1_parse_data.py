"""
Compares the UPPAAL results of the AFT and the VAFT of the same configurations: disruption probabilities
with confidence intervals, runtimes and number of runs. Prints the comparison table, draws the confidence
interval plot and optionally saves the table as a TSV file.
"""
import argparse
import decimal
import pathlib
from typing import Any, Dict, List, Sequence

import matplotlib.pyplot as plt
import numpy as np
import pandas
from scipy.stats import wasserstein_distance

from vaft_common import Log, Summary, describe_settings, existing_file, load_log, write_tsv

# Confidence interval plot
SHOW_PLOT = False  # True: also open the plot in a window (blocks until it is closed); it is always saved to --plot
Y_LIMITS = None    # None: y-axis fits the data automatically; or fixed limits, e.g. (0.005, 0.035)


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--aft-log', required=True, type=existing_file, help='UPPAAL log of the AFTs')
    parser.add_argument('--vaft-log', required=True, type=existing_file, help='UPPAAL log of the VAFTs')
    parser.add_argument('--plot', required=True, type=pathlib.Path, help='file for the confidence interval plot')
    parser.add_argument('--tsv', type=pathlib.Path, help='optional: also save the comparison table as TSV')
    return parser.parse_args(argv)


### Uses the first query of every configuration (the comparison runs only the first query)
def main(argv=None):
    args = parse_arguments(argv)
    summary = Summary('ex1_parse_data')
    generate_comparison_table_and_graph_single_measure(args.aft_log, args.vaft_log, args.plot, args.tsv, summary)
    summary.print()


def configuration_label(name: str) -> str:
    return name.replace('BreakIn_', '').replace('.xml', '').replace('_', '-')


def match_data_sets(data_sets_aft: List[dict], data_sets_vaft: List[dict], summary: Summary = None):
    """Pairs of AFT and VAFT data sets of the same configuration, in the order of the AFT log."""
    vaft_by_name = {}
    for data_set_vaft in data_sets_vaft:
        vaft_by_name.setdefault(data_set_vaft['name'], data_set_vaft)
    pairs = [(data_set_aft, vaft_by_name[data_set_aft['name']])
             for data_set_aft in data_sets_aft if data_set_aft['name'] in vaft_by_name]

    only_aft = sorted({ds['name'] for ds in data_sets_aft} - set(vaft_by_name))
    only_vaft = sorted(set(vaft_by_name) - {ds['name'] for ds in data_sets_aft})
    for side, names in (('AFT', only_aft), ('VAFT', only_vaft)):
        if names:
            text = f'{len(names)} configurations only in the {side} log, left out: {", ".join(names)}'
            print(f'[!] {text}')
            if summary is not None:
                summary.note(text)
    return pairs


def first_query(data_set: dict) -> dict:
    return data_set['data'][0]


def probability(data_set: dict):
    """(middle point, half span) of the probability interval of the first query."""
    return first_query(data_set)['probability']


def runs(data_set: dict):
    """(successful, total) runs of the first query."""
    query = first_query(data_set)
    return int(query['runs_success']), int(query['runs_total'])


def histogram(data_set: dict):
    """(start, bucket size, counts) of the histogram of the first query."""
    query_histogram = first_query(data_set)['histogram']
    if not query_histogram:
        raise ValueError(f'{data_set["name"]} ({data_set["type"]}) has no histogram (no successful run)')
    return (float(query_histogram['histogram_bounds'][0]), float(query_histogram['histogram_steps']),
            [int(count) for count in query_histogram['histogram_data']])


def load_data_set(from_path, tree_type, summary: Summary = None):
    """
    Loads an AFT or VAFT log and returns the configurations that have at least one
    query result. Configurations without a result and additional queries are reported.
    """
    log = load_log(from_path, tree_type)
    return comparison_data_sets(from_path, log, summary)


def comparison_data_sets(from_path, log: Log, summary: Summary = None):
    def note(text):
        print(f'[!] {text}')
        if summary is not None:
            summary.note(text)

    without_result = [data_set['name'] for data_set in log.data_sets if not data_set['data']]
    several_queries = [data_set['name'] for data_set in log.data_sets if len(data_set['data']) > 1]
    if without_result:
        note(f'{from_path}: {len(without_result)} configurations without a query result, left out: '
             f'{", ".join(without_result)}')
    if several_queries:
        note(f'{from_path}: {len(several_queries)} configurations with several queries, only the first one is used')
    if not log.complete:
        note(f'{from_path}: the run did not finish, the log is incomplete')
    return [data_set for data_set in log.data_sets if data_set['data']]


def generate_comparison_table_and_graph_single_measure(aft_log: pathlib.Path, vaft_log: pathlib.Path,
                                                       plot_file: pathlib.Path, tsv_file: pathlib.Path = None,
                                                       summary: Summary = None):
    summary = summary or Summary('comparison')
    log_aft = load_log(aft_log, 'AFT')
    log_vaft = load_log(vaft_log, 'VAFT')
    data_sets_aft = comparison_data_sets(aft_log, log_aft, summary)
    data_sets_vaft = comparison_data_sets(vaft_log, log_vaft, summary)
    summary.read(f'{aft_log} ({len(data_sets_aft)} configurations; {describe_settings(log_aft)})')
    summary.read(f'{vaft_log} ({len(data_sets_vaft)} configurations; {describe_settings(log_vaft)})')
    for key in ('alpha', 'epsilon', 'uppaal_seed'):
        if log_aft.settings.get(key) != log_vaft.settings.get(key):
            text = (f'[!] {key} differs between the logs: AFT {log_aft.settings.get(key)}, '
                    f'VAFT {log_vaft.settings.get(key)}')
            print(text)
            summary.note(text)

    rows = []
    for data_set_aft, data_set_vaft in match_data_sets(data_sets_aft, data_sets_vaft, summary):
        aft_probability, aft_half_width = probability(data_set_aft)
        vaft_probability, vaft_half_width = probability(data_set_vaft)
        aft_runs_successful, aft_runs_total = runs(data_set_aft)
        vaft_runs_successful, vaft_runs_total = runs(data_set_vaft)
        aft_time = (data_set_aft['time'] / 1000).quantize(decimal.Decimal('0'))
        vaft_time = (data_set_vaft['time'] / 1000).quantize(decimal.Decimal('0'))

        rows.append({'configuration': configuration_label(data_set_aft['name']),
                     'aft_probability': aft_probability,
                     'aft_ci_half_width': aft_half_width,
                     'vaft_probability': vaft_probability,
                     'vaft_ci_half_width': vaft_half_width,
                     'delta': aft_probability - vaft_probability,
                     'aft_time_s': aft_time,
                     'aft_runs_successful': aft_runs_successful,
                     'aft_runs_total': aft_runs_total,
                     'vaft_time_s': vaft_time,
                     'vaft_runs_successful': vaft_runs_successful,
                     'vaft_runs_total': vaft_runs_total,
                     'time_increase': (vaft_time / aft_time).quantize(decimal.Decimal('0.001'))})

    table = pandas.DataFrame(rows)
    print(table.to_string(index=False))
    if tsv_file is not None:
        write_tsv(table, tsv_file, summary)

    variant_aft = [(row['aft_probability'], row['aft_probability'] - row['aft_ci_half_width'],
                    row['aft_probability'] + row['aft_ci_half_width']) for row in rows]
    variant_vaft = [(row['vaft_probability'], row['vaft_probability'] - row['vaft_ci_half_width'],
                     row['vaft_probability'] + row['vaft_ci_half_width']) for row in rows]
    generate_ci_plot(variant_aft, variant_vaft, [row['configuration'] for row in rows], plot_file)
    summary.wrote(plot_file)
    summary.note(f'{len(rows)} configurations compared')
    return table


def generate_ci_plot(variant_aft: list[tuple[Any, Any, Any]], variant_vaft: list[tuple[Any, Any, Any]],
                     data_set_names: list[Any], plot_file: pathlib.Path):
    # ── Unpack ───────────────────────────────────────────────────────────────────
    p_a, lo_a, hi_a = zip(*variant_aft)
    p_b, lo_b, hi_b = zip(*variant_vaft)

    err_a = [
        [p - lo for p, lo in zip(p_a, lo_a)],  # lower error
        [hi - p for p, hi in zip(p_a, hi_a)],  # upper error
    ]
    err_b = [
        [p - lo for p, lo in zip(p_b, lo_b)],
        [hi - p for p, hi in zip(p_b, hi_b)],
    ]

    # ── Plot ─────────────────────────────────────────────────────────────────────
    n = len(data_set_names)
    x = np.arange(n)
    offset = 0.18  # horizontal separation between variants

    fig, ax = plt.subplots(figsize=(9, 6))

    ax.errorbar(
        x - offset, p_a,
        yerr=err_a,
        fmt="x",
        markersize=5,
        color="#2563EB",
        ecolor="#93C5FD",
        elinewidth=3,
        capsize=7,
        capthick=2,
        label="AFT",
        zorder=3,
    )

    ax.errorbar(
        x + offset, p_b,
        label="VAFT",
        yerr=err_b,
        fmt="x",
        markersize=5,
        color="#DC2626",
        ecolor="#FCA5A5",
        elinewidth=3,
        capsize=7,
        capthick=2,
        zorder=3,
    )

    # Highlight configs where CIs do NOT overlap
    for i in range(n):
        no_overlap = hi_a[i] < lo_b[i] or hi_b[i] < lo_a[i]
        if no_overlap:
            ax.axvspan(i - 0.45, i + 0.45, color="gold", alpha=0.25, zorder=1)

    # ── Formatting ───────────────────────────────────────────────────────────────
    ax.set_xticks(x)
    ax.set_xticklabels(data_set_names, rotation=30, ha="right")
    ax.set_ylabel("Probability of Disruption")
    if Y_LIMITS is not None:
        ax.set_ylim(*Y_LIMITS)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.1%}"))
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines[["top", "right"]].set_visible(False)

    plt.tight_layout()
    pathlib.Path(plot_file).parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(plot_file)
    if SHOW_PLOT:
        plt.show()
    plt.close(fig)


def load_runs(aft_files: Sequence[pathlib.Path], vaft_files: Sequence[pathlib.Path]) -> List[List[tuple]]:
    """One list of matched (AFT, VAFT) data set pairs per run; run i uses aft_files[i] and vaft_files[i]."""
    if len(aft_files) != len(vaft_files):
        raise ValueError(f'{len(aft_files)} AFT files but {len(vaft_files)} VAFT files, one of each per run is needed')
    return [match_data_sets(load_data_set(aft_file, 'AFT'), load_data_set(vaft_file, 'VAFT'))
            for aft_file, vaft_file in zip(aft_files, vaft_files)]


def values_per_configuration(runs: List[List[tuple]], value) -> Dict[str, List[tuple]]:
    """
    Configuration label -> one (AFT value, VAFT value) per run, in the order of the first run.
    Configurations missing in any run are left out (and reported), so every configuration has all runs.
    """
    per_configuration: Dict[str, List[tuple]] = {}
    for pairs in runs:
        for data_set_aft, data_set_vaft in pairs:
            per_configuration.setdefault(configuration_label(data_set_aft['name']), []).append(
                (value(data_set_aft), value(data_set_vaft)))
    incomplete = [name for name, values in per_configuration.items() if len(values) != len(runs)]
    if incomplete:
        print(f'[!] {len(incomplete)} configurations are not in every run and are left out: {", ".join(incomplete)}')
    return {name: values for name, values in per_configuration.items() if len(values) == len(runs)}


def generate_comparison_tables_and_graph(aft_files: Sequence[pathlib.Path], vaft_files: Sequence[pathlib.Path]):
    """Mean disruption probability per configuration over several runs, AFT vs. VAFT."""
    runs = load_runs(aft_files, vaft_files)
    per_configuration = values_per_configuration(runs, lambda data_set: probability(data_set)[0])

    rows = []
    for name, values in per_configuration.items():
        # Mean over all runs of this configuration
        aft_score = (sum(aft for aft, _ in values) / len(values)).quantize(
            decimal.Decimal('0.0000001'), rounding=decimal.ROUND_HALF_UP)
        vaft_score = (sum(vaft for _, vaft in values) / len(values)).quantize(
            decimal.Decimal('0.0000001'), rounding=decimal.ROUND_HALF_UP)
        percent_difference = (abs(aft_score - vaft_score) / ((aft_score + vaft_score) / 2)) * 100
        rows.append({'configuration': name, 'aft_mean_probability': aft_score, 'vaft_mean_probability': vaft_score,
                     'relative_difference_percent': percent_difference.quantize(
                         decimal.Decimal('0.001'), rounding=decimal.ROUND_HALF_UP),
                     'delta': aft_score - vaft_score})

    table = pandas.DataFrame(rows)
    print(f'Mean over {len(runs)} runs:')
    print(table.to_string(index=False))
    return table


def generate_delta_boxplots(aft_files: Sequence[pathlib.Path], vaft_files: Sequence[pathlib.Path]):
    """Distribution of AFT - VAFT (middle points of the intervals) over several runs, one box per configuration."""
    runs = load_runs(aft_files, vaft_files)
    per_configuration = values_per_configuration(runs, lambda data_set: float(probability(data_set)[0]))
    data_set_names = list(per_configuration)
    deltas = [[aft - vaft for aft, vaft in values] for values in per_configuration.values()]
    positions = range(1, len(data_set_names) + 1)

    plt.figure(figsize=(12, 6))
    plt.boxplot(deltas, positions=positions)
    plt.xticks(positions, data_set_names)

    ### change with raincloud
    for position, delta in zip(positions, deltas):
        plt.scatter(np.full(len(delta), position), delta, alpha=0.7)

    plt.xlabel("Configuration")
    plt.ylabel("Delta")
    plt.title("Distribution of Measurements per Scenario")

    plt.tight_layout()
    plt.show()


def generate_deviation_plot(data_sets_afts, data_sets_vafts):
    data_set_names = []
    aft_percentages = []
    vaft_percentages = []

    for data_set_aft, data_set_vaft in match_data_sets(data_sets_afts, data_sets_vafts):
        data_set_names.append(configuration_label(data_set_aft['name']))
        aft_percentages.append(probability(data_set_aft)[0])
        vaft_percentages.append(probability(data_set_vaft)[0])

    aft_percentages = np.array(aft_percentages, dtype=np.double)
    vaft_percentages = np.array(vaft_percentages, dtype=np.double)

    y = np.arange(len(data_set_names))

    bar_height = 0.35

    plt.figure(figsize=(10, 5))

    plt.barh(y - bar_height / 2, aft_percentages, bar_height, label="AFT",  color='C0')
    plt.barh(y + bar_height / 2, vaft_percentages, bar_height, label="VAFT",  color='C1')

    deltas = (aft_percentages - vaft_percentages)
    print(pandas.DataFrame({'configuration': data_set_names, 'aft': aft_percentages, 'vaft': vaft_percentages,
                            'delta': deltas}).to_string(index=False))

    plt.yticks(y, data_set_names)
    plt.xlabel("Disruption Rate")
    plt.xlim(0, 0.7)
    plt.title("Paired Scenario Comparison")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()
    plt.show()


def generate_histograms(data_sets_afts, data_sets_vafts):
    for data_set_aft, data_set_vaft in match_data_sets(data_sets_afts, data_sets_vafts):
        draw_histogram(data_set_aft)
        draw_histogram(data_set_vaft)


def draw_histogram(data_set):
    start_value, bucket_size, counts = histogram(data_set)

    # Create bin start positions
    starts = [start_value + i * bucket_size for i in range(len(counts))]

    plt.bar(starts, counts, width=bucket_size, align='edge', edgecolor='black')
    plt.xlabel("Value")
    plt.ylabel("Frequency")
    plt.title(data_set['name'] + ' ' + data_set['type'])

    plt.show()


if __name__ == '__main__':
    main()
