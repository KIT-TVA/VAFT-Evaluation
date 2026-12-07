"""
Computes the feature impacts of one project: once over all configurations and once per sample
(uniform random sampling), each written as one TSV file.

Output:
  <all-configurations-output>/<Project>-all-configurations_impacts.tsv
  <samples-output>/<sample size>/<Project>-<sample size>-<sample id>_impacts.tsv
"""
import argparse
import decimal
import pathlib
from collections import Counter, defaultdict

import pandas

from vaft_common import (Summary, all_configurations_impacts_file_name, check_results_log, decimal_to_time,
                         describe_settings, existing_dir, existing_file, filter_data_set_for_sample_configs,
                         load_config_sets, load_log, parse_sample_set_name, progress, sample_impacts_file_name,
                         sample_size_key, write_tsv)


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--project', required=True, help='project name, used in the output file names')
    parser.add_argument('--results-file', required=True, type=existing_file,
                        help='UPPAAL results of all configurations')
    parser.add_argument('--sample-sets', required=True, type=existing_dir,
                        help='folder with the sample set files (<name>-<sample size>-<sample id>.txt)')
    parser.add_argument('--all-configurations-output', required=True, type=pathlib.Path,
                        help='folder for the impacts over all configurations')
    parser.add_argument('--samples-output', required=True, type=pathlib.Path,
                        help='folder for the impacts per sample (one subfolder per sample size)')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_arguments(argv)
    summary = Summary(f'ex2_pr_queries ({args.project})')

    log = load_log(args.results_file)
    all_data_sets = log.data_sets
    summary.read(f'{args.results_file} ({describe_settings(log)})')
    check_results_log(args.results_file, log, args.project, summary)
    all_data_sets.sort(key=lambda x: x['top_probability'][0], reverse=True)
    # Sorted, so the impact tables have the same row order in every run (ties in avg_with included)
    all_features = sorted({feature for data_set in all_data_sets for feature in data_set['features']})
    print_overview(all_data_sets)

    # All configurations
    print('[*] Computing the impacts over all configurations')
    impacts = feature_impact(all_data_sets, all_features)
    write_tsv(impacts, args.all_configurations_output.joinpath(all_configurations_impacts_file_name(args.project)),
              summary)

    # One impact file per sample
    config_sets = load_config_sets(args.sample_sets)
    summary.read(f'{args.sample_sets} ({len(config_sets)} sample set files)')
    samples_per_size = Counter()
    for config_name, config_set in progress(config_sets, len(config_sets), '[*] Samples'):
        sample_size, sample_id = parse_sample_set_name(config_name)
        data_sets = filter_data_set_for_sample_configs(all_data_sets, config_set)

        impacts = feature_impact(data_sets, all_features)
        path = args.samples_output.joinpath(sample_size, sample_impacts_file_name(args.project, sample_size, sample_id))
        write_tsv(impacts, path)
        samples_per_size[sample_size] += 1

    summary.wrote(f'{args.samples_output} ({sum(samples_per_size.values())} sample impact files)')
    summary.note(f'{len(all_data_sets)} configurations, {len(all_features)} features')
    summary.note('samples per sample size: ' + ', '.join(
        f'{size}: {count}' for size, count in sorted(samples_per_size.items(), key=lambda item: sample_size_key(item[0]))))
    summary.print()


def print_overview(all_data_sets):
    """The ten most disruption-prone configurations, the average disruption probability and the runtimes."""
    for point in all_data_sets[:11]:
        print(f'{point["name"]}: {point["top_probability"][0]}+-{point["top_probability"][1]}; '
              f'Config: {point["features"]}')

    average_overall = sum(data_set['top_probability'][0] for data_set in all_data_sets) / decimal.Decimal(
        len(all_data_sets))
    print(f'Overall disruption average: {average_overall}')

    print('[###] Time taken [###]')
    time_taken = time_of_analysis(all_data_sets)
    print(f'Longest: {decimal_to_time(time_taken["longest_runtime"]["time"])}')
    print(f'Shortest: {decimal_to_time(time_taken["shortest_runtime"]["time"])}')
    print(f'Average: {decimal_to_time(time_taken["average_runtime"])}')


def time_of_analysis(data_sets):
    longest_runtime_dataset = max(data_sets, key=lambda data_set: data_set['time'])
    shortest_runtime_dataset = min(data_sets, key=lambda data_set: data_set['time'])
    average_runtime = sum(data_set['time'] for data_set in data_sets) / decimal.Decimal(len(data_sets))

    return {
        'longest_runtime': longest_runtime_dataset,
        'shortest_runtime': shortest_runtime_dataset,
        'average_runtime': average_runtime
    }


def mean_val(values):
    return decimal.Decimal(sum(values)) / decimal.Decimal(len(values)) if values else None


def feature_impact(data_sets, all_features) -> pandas.DataFrame:
    present, absent, cleaned_average_delta = defaultdict(list), defaultdict(list), defaultdict(dict)
    for ds in data_sets:
        v = ds['top_probability'][0]  # just the value
        for f in all_features:
            (present if f in ds['features'] else absent)[f].append(v)

    ### Cleaned average metric
    for feature in all_features:
        data_sets_with_feature = []
        data_sets_without_feature = []
        ### sort configs
        for data_set in data_sets:
            if feature in data_set['features']:
                data_sets_with_feature.append(data_set)
            else:
                data_sets_without_feature.append(data_set)
        ### Collect opposition: for every configuration with the feature, the configuration with exactly the same
        ### features except this one. Lookup by feature list (in the order of the results file); if several
        ### configurations have the same feature list, the first one is used.
        without_by_features = {}
        for data_set_without_feature in data_sets_without_feature:
            without_by_features.setdefault(tuple(data_set_without_feature['features']), data_set_without_feature)
        data_sets_matched = []
        for data_set_with_feature in data_sets_with_feature:
            remaining_features = data_set_with_feature['features'].copy()
            remaining_features.remove(feature)
            data_set_without_feature = without_by_features.get(tuple(remaining_features))
            if data_set_without_feature is not None:
                data_sets_matched.append((data_set_with_feature, data_set_without_feature))

        disruption_probabilities = []

        for data_set_with_feature, data_set_without_feature in data_sets_matched:
            disruption_probabilities.append(data_set_with_feature['top_probability'][0] - data_set_without_feature['top_probability'][0])

        cleaned_average_delta[feature] = {
            'data_sets_with': len(data_sets_with_feature),
            'data_sets_without': len(data_sets_without_feature),
            'matches': len(data_sets_matched),
            'cleaned_average_delta': mean_val(disruption_probabilities),
        }

    impact_results = [{
        'feature': f,
        'cleaned_average_delta': cleaned_average_delta[f]['cleaned_average_delta'],
        'data_sets_with': cleaned_average_delta[f]['data_sets_with'],
        'data_sets_without': cleaned_average_delta[f]['data_sets_without'],
        'matches': cleaned_average_delta[f]['matches'],
        'avg_with': mean_val(present[f]),
        'avg_without': mean_val(absent[f]),
        'delta':
            (mean_val(present[f]) - mean_val(absent[f]))
            if present[f] and absent[f] else None}
        for f in all_features]

    impacts = pandas.DataFrame(impact_results, index=None)
    impacts.sort_values(by='avg_with', ascending=False, inplace=True, kind='stable')
    return impacts


if __name__ == '__main__':
    main()
