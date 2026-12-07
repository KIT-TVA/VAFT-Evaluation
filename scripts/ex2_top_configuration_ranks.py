"""
For every sample (one sample file = one set of configurations), find its most disruption-prone configuration
(highest top-event probability, using the middle point of the probability interval) and rank it among
ALL configurations of the project (rank 1 = most disruption-prone configuration overall). Equal values share
the best rank; DENSE_RANKING decides how the ranks continue after a tie.
If several configurations of a sample share the highest probability, the first one is reported as the most
disruptive configuration; its rank and probability are the same for all of them.

Writes two tables of one project into --tables-dir:
  <Project>-random-top_configuration_ranks_per_sample.tsv   one row per sample file (intermediate values)
  <Project>-random-top_configuration_ranks_aggregated.tsv   mean / median per sample size, plus a baseline row
The all-systems table is created from the aggregated tables with ex2_combine_tables.py.
"""
import argparse
import bisect
import pathlib

import pandas

from vaft_common import (Summary, check_results_log, describe_settings, existing_dir, existing_file,
                         filter_data_set_for_sample_configs, load_config_sets, load_log, parse_sample_set_name,
                         project_table_file_name, sample_size_key, write_tsv)

BASELINE_LABEL = 'all_configurations'

# Ranking of ties, e.g. probabilities 0.9, 0.5, 0.5, 0.1:
#   True  (dense):       1, 2, 2, 3  -> the next rank after a tie is the next number
#   False (competition): 1, 2, 2, 4  -> the next rank skips the tied positions
DENSE_RANKING = False


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--project', required=True, help='project name, used in the output file names')
    parser.add_argument('--results-file', required=True, type=existing_file,
                        help='UPPAAL results of all configurations')
    parser.add_argument('--sample-sets', required=True, type=existing_dir,
                        help='folder with the sample set files (<name>-<sample size>-<sample id>.txt)')
    parser.add_argument('--tables-dir', required=True, type=pathlib.Path, help='folder for the rank tables')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_arguments(argv)
    summary = Summary(f'ex2_top_configuration_ranks ({args.project})')

    def warn(text: str):
        print(f'[!] {text}')
        summary.note(text)

    # top_probability = (middle point, half span); data sets without a top event result are dropped
    log = load_log(args.results_file)
    loaded_data_sets = log.data_sets
    summary.read(f'{args.results_file} ({describe_settings(log)})')
    check_results_log(args.results_file, log, args.project, summary)
    all_data_sets = [data_set for data_set in loaded_data_sets if isinstance(data_set['top_probability'], tuple)]
    if len(all_data_sets) < len(loaded_data_sets):
        warn(f'{len(loaded_data_sets) - len(all_data_sets)} of {len(loaded_data_sets)} configurations have no '
             f'disruption probability and are left out of the ranking')
    config_sets = load_config_sets(args.sample_sets)
    summary.read(f'{args.sample_sets} ({len(config_sets)} sample set files)')

    per_sample = rank_top_configuration_per_sample(all_data_sets, config_sets, warn)
    aggregated = aggregate_per_sample_size(per_sample, all_data_sets)
    per_sample.insert(0, 'project', args.project)
    aggregated.insert(0, 'project', args.project)

    write_tsv(per_sample, args.tables_dir.joinpath(project_table_file_name(args.project, 'top_configuration_ranks_per_sample')),
              summary)
    write_tsv(aggregated, args.tables_dir.joinpath(project_table_file_name(args.project, 'top_configuration_ranks_aggregated')),
              summary)
    summary.note(f'{len(all_data_sets)} ranked configurations, {len(per_sample)} samples, '
                 f'{"dense" if DENSE_RANKING else "competition"} ranking')
    summary.print()


def rank_top_configuration_per_sample(all_data_sets, config_sets, warn=print) -> pandas.DataFrame:
    total = len(all_data_sets)
    ranked_probabilities = ranking_basis(all_data_sets)

    def baseline_rank(probability):
        # 1 + number of (distinct, if dense) probabilities that are strictly higher
        return 1 + len(ranked_probabilities) - bisect.bisect_right(ranked_probabilities, probability)

    rows = []
    samples_with_missing_results = 0
    samples_with_tied_maximum = 0
    for config_name, config_set in config_sets:
        sample_size, sample_id = parse_sample_set_name(config_name)

        sampled_data_sets = filter_data_set_for_sample_configs(all_data_sets, config_set)
        if not sampled_data_sets:
            warn(f'{config_name}: none of the sampled configurations found in the results, skipped')
            continue

        top = max(sampled_data_sets, key=lambda data_set: data_set['top_probability'][0])
        top_probability = top['top_probability'][0]
        if len(sampled_data_sets) < len(config_set):
            samples_with_missing_results += 1
        if sum(data_set['top_probability'][0] == top_probability for data_set in sampled_data_sets) > 1:
            samples_with_tied_maximum += 1
        rank = baseline_rank(top_probability)

        rows.append({'sample_size': sample_size,
                     'sample_id': sample_id,
                     'sample_file': config_name,
                     'configurations_in_sample': len(config_set),
                     'configurations_with_results': len(sampled_data_sets),
                     'most_disruptive_configuration': top['name'],
                     'most_disruptive_configuration_features': ','.join(sorted(top['features'])),
                     'disruption_probability': float(top_probability),
                     'rank_among_all_configurations': rank,
                     'total_configurations': total})

    if samples_with_missing_results:
        warn(f'{samples_with_missing_results} of {len(rows)} samples contain configurations without results '
             f'(see configurations_with_results vs. configurations_in_sample)')
    if samples_with_tied_maximum:
        warn(f'{samples_with_tied_maximum} of {len(rows)} samples have several configurations with the highest '
             f'probability; the first one is reported')

    per_sample = pandas.DataFrame(rows)
    if per_sample.empty:
        return per_sample
    # Sort numerically by sample size (N20 < N100), then by sample id
    per_sample['_size'] = per_sample['sample_size'].map(sample_size_key)
    per_sample['_id'] = per_sample['sample_id'].map(sample_size_key)
    return per_sample.sort_values(['_size', '_id']).drop(columns=['_size', '_id']).reset_index(drop=True)


def ranking_basis(all_data_sets):
    """Sorted probabilities to rank against (only distinct values if dense)."""
    probabilities = [data_set['top_probability'][0] for data_set in all_data_sets]
    if DENSE_RANKING:
        probabilities = set(probabilities)
    return sorted(probabilities)


def aggregate_per_sample_size(per_sample: pandas.DataFrame, all_data_sets) -> pandas.DataFrame:
    total = len(all_data_sets)
    best_probability = max(data_set['top_probability'][0] for data_set in all_data_sets)
    baseline = pandas.DataFrame([{'sample_size': BASELINE_LABEL,
                                  'mean_rank_among_all_configurations': 1,
                                  'median_rank_among_all_configurations': 1,
                                  'mean_disruption_probability': float(best_probability),
                                  'median_disruption_probability': float(best_probability),
                                  'total_configurations': total}])
    if per_sample.empty:
        return baseline

    aggregated = per_sample.groupby('sample_size', sort=False).agg(
        mean_rank_among_all_configurations=('rank_among_all_configurations', 'mean'),
        median_rank_among_all_configurations=('rank_among_all_configurations', 'median'),
        mean_disruption_probability=('disruption_probability', 'mean'),
        median_disruption_probability=('disruption_probability', 'median'),
    ).reset_index()
    aggregated['total_configurations'] = total
    return pandas.concat([baseline, aggregated], ignore_index=True)


if __name__ == '__main__':
    main()