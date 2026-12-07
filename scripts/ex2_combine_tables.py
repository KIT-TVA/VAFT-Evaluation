"""
Stacks per-project tables (e.g. the aggregated deviation or rank tables) into one all-systems table.
The projects appear in the order the input files are given; the rows of each file keep their order.
"""
import argparse
import pathlib

import pandas

from vaft_common import Summary, existing_file, write_tsv


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--inputs', required=True, nargs='+', type=existing_file,
                        help='per-project tables to stack, in the order they should appear')
    parser.add_argument('--output', required=True, type=pathlib.Path, help='the all-systems table to write')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_arguments(argv)
    summary = Summary('ex2_combine_tables')

    tables = []
    for path in args.inputs:
        table = pandas.read_csv(path, sep='\t')
        summary.read(f'{path} ({len(table)} rows)')
        tables.append(table)

    columns = list(tables[0].columns)
    for path, table in zip(args.inputs[1:], tables[1:]):
        if list(table.columns) != columns:
            raise SystemExit(f'[!] {path} has different columns than {args.inputs[0]}, tables cannot be combined:\n'
                             f'    {list(table.columns)}\n    {columns}')

    combined = pandas.concat(tables, ignore_index=True)
    write_tsv(combined, args.output, summary)
    summary.note(f'{len(combined)} rows from {len(tables)} tables')
    summary.print()


if __name__ == '__main__':
    main()
