"""
Runs the ex2 evaluation for all projects (impacts, deviation tables and boxplots, top configuration ranks)
and then combines the per-project tables into the all-systems tables.

All paths are built from --data-dir (default: the data folder next to the script folder) with the folder
layout below. Each step can also be run on its own; see the --help of the individual scripts.
"""
import argparse
import pathlib

import ex2_boxplots
import ex2_combine_tables
import ex2_pr_queries
import ex2_top_configuration_ranks
from vaft_common import (SAMPLE_TYPE, all_configurations_impacts_file_name, all_systems_table_file_name,
                         project_table_file_name)

# (project name, UPPAAL results file of all configurations in the data folder). The order is the order of
# the projects in the all-systems tables.
PROJECTS = [
    ('BreakIn', 'sampling-BreakIn-log-pinned.tsv'),
    ('BodyComfortSystem', 'sampling-BodyComfortSystem-log-pinned.tsv'),
    ('Pipeline', 'sampling-Pipeline-log-pinned.tsv'),
]


def project_log(text: str):
    project, separator, path = text.partition('=')
    known = [name for name, _ in PROJECTS]
    if not separator or project not in known:
        raise argparse.ArgumentTypeError(f'expected PROJECT=FILE with PROJECT one of {", ".join(known)}, got "{text}"')
    return project, pathlib.Path(path)


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data-dir', type=pathlib.Path, required=True,
                        help='Path to data folder')
    parser.add_argument('--samples-dir', type=pathlib.Path,
                        help='folder with <Project>/random/ sample sets (default: <data-dir>/../samples)')
    parser.add_argument('--log', dest='logs', action='append', type=project_log, default=[], metavar='PROJECT=FILE',
                        help='results log of a project instead of the file named in PROJECTS; if given, only '
                             'these projects are evaluated (can be given several times)')
    parser.add_argument('--no-plots', action='store_true', help='skip the boxplots')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_arguments(argv)
    data_dir = args.data_dir
    samples_root = args.samples_dir or data_dir.parent.joinpath('samples')
    logs = dict(args.logs)
    projects = [(project, logs[project]) for project, _ in PROJECTS if project in logs] if logs else \
        [(project, data_dir.joinpath(file_name)) for project, file_name in PROJECTS]

    deviation_tables, rank_tables = [], []
    for project, results_file in projects:
        # Folder layout
        sample_sets = samples_root.joinpath(project, SAMPLE_TYPE)
        project_dir = data_dir.joinpath(project)
        samples_dir = project_dir.joinpath(SAMPLE_TYPE)
        figures_dir = project_dir.joinpath('figures')

        print(f'\n########## {project} ##########')
        ex2_pr_queries.main([
            '--project', project, '--results-file', str(results_file), '--sample-sets', str(sample_sets),
            '--all-configurations-output', str(project_dir), '--samples-output', str(samples_dir)])

        plot_arguments = ['--no-plots'] if args.no_plots else ['--figures-dir', str(figures_dir)]
        ex2_boxplots.main([
            '--project', project,
            '--all-configurations-impacts', str(project_dir.joinpath(all_configurations_impacts_file_name(project))),
            '--sample-impacts', str(samples_dir), '--tables-dir', str(samples_dir), *plot_arguments])

        ex2_top_configuration_ranks.main([
            '--project', project, '--results-file', str(results_file), '--sample-sets', str(sample_sets),
            '--tables-dir', str(samples_dir)])

        deviation_tables.append(samples_dir.joinpath(project_table_file_name(project, 'impact_deviation_aggregated')))
        rank_tables.append(samples_dir.joinpath(project_table_file_name(project, 'top_configuration_ranks_aggregated')))

    print('\n########## All systems ##########')
    for name, tables in (('impact_deviation_aggregated', deviation_tables),
                         ('top_configuration_ranks_aggregated', rank_tables)):
        ex2_combine_tables.main([
            '--inputs', *map(str, tables),
            '--output', str(data_dir.joinpath(all_systems_table_file_name(name)))])


if __name__ == '__main__':
    main()
