"""
Compares the feature impacts of one project's samples with the impacts over all configurations.

Writes two tables into --tables-dir:
  <Project>-random-impact_deviation_per_feature.tsv
  <Project>-random-impact_deviation_aggregated.tsv
and, unless --no-plots is given, one boxplot per feature into --figures-dir.
The all-systems table is created from the aggregated tables with ex2_combine_tables.py.
"""
import argparse
import os
import pathlib
import re
from typing import List, Optional, Tuple

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from vaft_common import (Summary, existing_dir, existing_file, project_table_file_name, sample_impacts_pattern,
                         sample_size_key, write_tsv)

SAMPLE_TYPE_LABEL = 'Uniform Random Sampling'

FEATURE_COLUMN = 'feature'
METRIC = 'cleaned_average_delta'
METRIC_LABEL = 'Feature Impact'
MATCHES_COLUMN = 'matches'  # number of configuration pairs (with / without the feature) behind the impact

# Output
OUTPUT_FORMAT = 'png'

# Figure options
SHOW_POINTS = True  # True: draw every single value as a jittered point on top of each box; False: boxes only
BOX_COLOR = plt.cm.tab10.colors[0]

# Deviation tables: values are rounded to this many decimals to remove floating point noise (e.g. -1.4e-17 -> 0)
DEVIATION_DECIMALS = 12

DEVIATION_STATISTICS = {'mean_signed_deviation': ('signed_deviation', 'mean'),
                        'median_signed_deviation': ('signed_deviation', 'median'),
                        'mean_absolute_deviation': ('absolute_deviation', 'mean'),
                        'median_absolute_deviation': ('absolute_deviation', 'median')}

# Column order of the deviation tables
PER_FEATURE_COLUMNS = ['project', 'sample_size', 'feature', 'all_configurations_impact',
                       'samples_with_configuration_pairs', 'total_configuration_pairs',
                       'mean_configuration_pairs_per_sample', *DEVIATION_STATISTICS]
AGGREGATED_COLUMNS = ['project', 'sample_size', 'features_with_configuration_pairs', 'deviations',
                      'mean_total_configuration_pairs', 'mean_configuration_pairs_per_sample',
                      *DEVIATION_STATISTICS]

# Debug filter: only plot these features. Set to None to plot everything.
ONLY_FEATURES = None  # {'Safety Function'}


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--project', required=True, help='project name, as used in the impact file names')
    parser.add_argument('--all-configurations-impacts', required=True, type=existing_file,
                        help='impact file over all configurations (from ex2_pr_queries.py)')
    parser.add_argument('--sample-impacts', required=True, type=existing_dir,
                        help='folder with one subfolder of sample impact files per sample size')
    parser.add_argument('--tables-dir', required=True, type=pathlib.Path, help='folder for the deviation tables')
    parser.add_argument('--figures-dir', type=pathlib.Path, help='folder for the boxplots (not needed with --no-plots)')
    parser.add_argument('--no-plots', action='store_true', help='only write the tables, no boxplots')
    args = parser.parse_args(argv)
    if not args.no_plots and args.figures_dir is None:
        parser.error('--figures-dir is required unless --no-plots is given')
    return args


def main(argv=None):
    args = parse_arguments(argv)
    summary = Summary(f'ex2_boxplots ({args.project})')

    baselines, baseline_matches = load_all_configurations(args.all_configurations_impacts)
    summary.read(args.all_configurations_impacts)
    samples = load_samples(args.sample_impacts, args.project)
    summary.read(f'{args.sample_impacts} ({sum(len(sample["dataframes"]) for sample in samples)} sample impact files '
                 f'in {len(samples)} sample sizes)')
    report_exclusions(args.project, baselines, samples, summary)

    if not args.no_plots:
        figures = generate_boxplots_per_feature(baselines, samples, args.figures_dir)
        summary.wrote(f'{args.figures_dir} ({figures} boxplots)')
    write_deviation_tables(baselines, baseline_matches, samples, args.tables_dir, args.project, summary)
    summary.print()


# ---------------------------------------------------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------------------------------------------------

def load_all_configurations(path_all_configs_impacts: pathlib.Path) -> Tuple[pd.Series, pd.Series]:
    """
    Impact (cleaned_average_delta) and number of configuration pairs over all configurations, both indexed by
    feature (file order is kept).
    """
    dataframe = pd.read_csv(path_all_configs_impacts, sep='\t').drop_duplicates(FEATURE_COLUMN).set_index(FEATURE_COLUMN)
    return dataframe[METRIC], dataframe[MATCHES_COLUMN]


def load_samples(path_sample_type: pathlib.Path, project: str) -> List[dict]:
    """All sample folders (N10, N20, ...) sorted numerically, each with its loaded impact files."""
    folders = [path_sample_type.joinpath(name) for name in os.listdir(path_sample_type)
               if path_sample_type.joinpath(name).is_dir()]
    folders.sort(key=lambda folder: sample_size_key(folder.name))
    return [{'name': folder.name, 'dataframes': load_sample_dataframes(folder, project)} for folder in folders]


def load_sample_dataframes(sample_folder: pathlib.Path, project: str) -> List[pd.DataFrame]:
    """
    Loads the feature impact file of every sample of a sample folder, indexed by feature. Only files named
    <Project>-<sample size>-<sample id>_impacts.tsv are used (no pair impact files, no mean / median files).
    """
    pattern = sample_impacts_pattern(project, sample_folder.name)
    file_names = sorted(
        name for name in os.listdir(sample_folder)
        if sample_folder.joinpath(name).is_file()
        and (match := pattern.fullmatch(name)) is not None
        and not match.group('sample_id').endswith('_pair'))
    return [pd.read_csv(sample_folder.joinpath(name), sep='\t').drop_duplicates(FEATURE_COLUMN).set_index(FEATURE_COLUMN)
            for name in file_names]


def sample_values(sample: dict, feature: str) -> List[float]:
    """The metric value of the feature in each sample file of a sample folder (missing values dropped)."""
    values = [df[METRIC].get(feature) for df in sample['dataframes'] if METRIC in df.columns]
    return [value for value in values if pd.notna(value)]


def sample_matches(sample: dict, feature: str) -> List[int]:
    """Number of configuration pairs of the feature in each sample file (feature missing in a file = 0 pairs)."""
    return [int(df[MATCHES_COLUMN].get(feature, 0)) for df in sample['dataframes'] if MATCHES_COLUMN in df.columns]


def report_exclusions(project: str, baselines: pd.Series, samples: List[dict], summary: Summary):
    """Prints what is left out of the tables, so nothing is excluded silently (also listed in the summary)."""
    def warn(text: str):
        print(f'[!] {text}')
        summary.note(text)

    without_pairs = [feature for feature, baseline in baselines.items() if pd.isna(baseline)]
    if without_pairs:
        warn(f'{project}: {len(without_pairs)} of {len(baselines)} features have no configuration pair over all '
             f'configurations and are left out of the deviation tables: {", ".join(map(str, without_pairs))}')
    for sample in samples:
        if not sample['dataframes']:
            warn(f'{project}/{sample["name"]}: no sample impact files found')
        without_matches = sum(MATCHES_COLUMN not in df.columns for df in sample['dataframes'])
        if without_matches:
            warn(f'{project}/{sample["name"]}: {without_matches} of {len(sample["dataframes"])} sample files have '
                 f'no "{MATCHES_COLUMN}" column and are left out of the configuration pair means')


def mean_or_nan(values: List[float]) -> float:
    return sum(values) / len(values) if values else float('nan')


# ---------------------------------------------------------------------------------------------------------------------
# Deviation from the all-configurations baseline
# ---------------------------------------------------------------------------------------------------------------------

def write_deviation_tables(baselines: pd.Series, baseline_matches: pd.Series, samples: List[dict],
                           path_out: pathlib.Path, project: str, summary: Summary):
    """
    Deviation of each sample value from the all-configurations value (signed: sample - baseline, absolute: |...|).
    Writes two TSVs into path_out:
      - per feature and sample size: mean and median of the signed and absolute deviation, plus the mean
        number of configuration pairs per sample file (files without a pair count as 0) and the number of
        configuration pairs over all configurations. Features without any pair in a sample size are kept
        (samples_with_configuration_pairs = 0, no deviation), so missing pairs stay visible.
      - per sample size, aggregated over all features (all deviations pooled), plus both pair counts
        averaged over all features of the per-feature table (also those without a pair in the samples)
    Features without a baseline value are skipped.
    """
    rows = []
    for sample in samples:
        for feature, baseline in baselines.items():
            if pd.isna(baseline):
                continue
            for value in sample_values(sample, feature):
                rows.append({'sample_size': sample['name'], 'feature': feature, 'baseline': baseline,
                             'signed_deviation': value - baseline, 'absolute_deviation': abs(value - baseline)})

    if not rows:
        print(f'[!] {project}: no deviations to compute, no tables written')
        summary.note(f'{project}: no deviations to compute, no tables written')
        return
    deviations = pd.DataFrame(rows)
    per_feature = deviations.groupby(['sample_size', 'feature'], sort=False).agg(
        samples_with_configuration_pairs=('signed_deviation', 'size'), **DEVIATION_STATISTICS).reset_index()

    aggregated = deviations.groupby('sample_size', sort=False).agg(
        features_with_configuration_pairs=('feature', 'nunique'), deviations=('signed_deviation', 'size'),
        **DEVIATION_STATISTICS).reset_index()

    # Configuration pairs: one row per sample size and feature (also those without any pair in the samples)
    pairs = pd.DataFrame([{'sample_size': sample['name'], 'feature': feature,
                           'mean_configuration_pairs_per_sample': mean_or_nan(sample_matches(sample, feature)),
                           'total_configuration_pairs': baseline_matches.get(feature)}
                          for sample in samples for feature, baseline in baselines.items() if pd.notna(baseline)])
    per_feature = pairs.merge(per_feature, on=['sample_size', 'feature'], how='left')
    per_feature['all_configurations_impact'] = per_feature['feature'].map(baselines)
    per_feature['samples_with_configuration_pairs'] = \
        per_feature['samples_with_configuration_pairs'].fillna(0).astype(int)

    # Pair counts per sample size, averaged over the features of the per-feature table
    pair_means = per_feature.groupby('sample_size', sort=False).agg(
        mean_total_configuration_pairs=('total_configuration_pairs', 'mean'),
        mean_configuration_pairs_per_sample=('mean_configuration_pairs_per_sample', 'mean')).reset_index()
    aggregated = pair_means.merge(aggregated, on='sample_size', how='left')
    counts = ['features_with_configuration_pairs', 'deviations']
    aggregated[counts] = aggregated[counts].fillna(0).astype(int)

    per_feature.insert(0, 'project', project)
    aggregated.insert(0, 'project', project)
    per_feature = round_deviations(per_feature[PER_FEATURE_COLUMNS])
    aggregated = round_deviations(aggregated[AGGREGATED_COLUMNS])

    write_tsv(per_feature, path_out.joinpath(project_table_file_name(project, 'impact_deviation_per_feature')), summary)
    write_tsv(aggregated, path_out.joinpath(project_table_file_name(project, 'impact_deviation_aggregated')), summary)


def round_deviations(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Rounds all deviation columns; adding 0.0 turns -0.0 into 0.0."""
    columns = [column for column in dataframe.columns if column.endswith('_deviation')]
    dataframe[columns] = dataframe[columns].round(DEVIATION_DECIMALS) + 0.0
    return dataframe


# ---------------------------------------------------------------------------------------------------------------------
# Boxplots
# ---------------------------------------------------------------------------------------------------------------------

def generate_boxplots_per_feature(baselines: pd.Series, samples: List[dict], path_to_figures: pathlib.Path) -> int:
    """
    Creates one figure per feature. Each figure contains one boxplot per sample folder, showing the
    distribution of cleaned_average_delta over all sample files in that folder (one value per file).
    The all-configurations value is drawn as a red dashed horizontal line, zero as a thin grey line.
    Returns the number of figures written.
    """
    path_to_figures.mkdir(parents=True, exist_ok=True)
    width = max(6.0, 0.5 * len(samples) + 1.5)
    figures = 0

    for feature, baseline in baselines.items():
        if ONLY_FEATURES is not None and feature not in ONLY_FEATURES: continue

        # Folders without any value are kept (empty list), so every plot shows the same boxes in the same order
        entries = [{'name': sample['name'], 'values': sample_values(sample, feature)} for sample in samples]
        # Features without any value in any sample folder get no figure
        if not any(entry['values'] for entry in entries):
            continue

        fig, ax = plt.subplots(figsize=(width, 5.0))
        draw_boxplots(ax, entries, None if pd.isna(baseline) else baseline)

        fig.suptitle(f'{feature}: Sample Distribution vs. All Configurations', fontsize=14)
        fig.tight_layout(rect=(0, 0, 1, 0.97))
        fig.savefig(path_to_figures.joinpath(f'feature_boxplot-{to_safe_filename(feature)}.{OUTPUT_FORMAT}'),
                    bbox_inches='tight', dpi=300)
        plt.close(fig)
        figures += 1
    return figures


def draw_boxplots(ax, entries: List[dict], baseline: Optional[float]):
    positions = list(range(1, len(entries) + 1))

    # Boxes (only for folders that have data)
    filled = [(pos, entry) for pos, entry in zip(positions, entries) if entry['values']]
    boxes = ax.boxplot([entry['values'] for _, entry in filled], positions=[pos for pos, _ in filled],
                       widths=0.6, patch_artist=True, showfliers=not SHOW_POINTS)
    for box, median in zip(boxes['boxes'], boxes['medians']):
        box.set_facecolor(BOX_COLOR)
        box.set_alpha(0.45)
        median.set_color('black')

    # Optional: every single value as a jittered point
    if SHOW_POINTS:
        rng = np.random.default_rng(0)
        for pos, entry in filled:
            jitter = rng.uniform(-0.18, 0.18, len(entry['values']))
            ax.scatter(pos + jitter, entry['values'], s=9, alpha=0.7, color=BOX_COLOR,
                       edgecolors='none', zorder=3)

    # Folders without data
    for pos, entry in zip(positions, entries):
        if not entry['values']:
            ax.text(pos, 0.5, 'no data', transform=ax.get_xaxis_transform(), rotation=90,
                    ha='center', va='center', fontsize=8, color='grey')

    ax.set_xlim(0.5, len(entries) + 0.5)
    ax.set_xticks(positions)
    ax.set_xticklabels([f'{entry["name"]}\n(n={len(entry["values"])})' for entry in entries],
                       rotation=45, ha='right', fontsize=8)

    if baseline is not None:
        ax.axhline(baseline, color='red', linestyle='--', linewidth=2, label='All Configurations')
        ax.legend(loc='upper right', fontsize=8)

    # Zero line only where it is already inside the plotted range, so it never stretches the axis
    low, high = ax.get_ylim()
    if low < 0 < high:
        ax.axhline(0, color='grey', linestyle='-', linewidth=0.8, zorder=0)

    ax.set_ylabel(METRIC_LABEL)
    ax.set_title(SAMPLE_TYPE_LABEL, fontsize=10, fontweight='bold', color=BOX_COLOR)


def to_safe_filename(name: str) -> str:
    return re.sub(r'[^A-Za-z0-9_.-]+', '_', name).strip('_')[:150]


if __name__ == '__main__':
    main()