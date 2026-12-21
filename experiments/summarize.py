"""Descriptive summaries, retaining failure denominators. No invented conclusions."""
import argparse
import csv
import statistics
from pathlib import Path
from experiments.common import write_csv


def main(directory):
    path = Path(directory)
    with (path/'results.csv').open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    summaries = []
    for method in sorted({r['method'] for r in rows}):
        group = [r for r in rows if r['method']==method]
        out = dict(method=method, n=len(group), mode=group[0]['mode'],
            failures=sum(r['status'] in ('failed','generation_failed','evaluation_failed') for r in group))
        for flag in ('no_result','executable','basic_constraints_pass'):
            if flag in group[0]:
                out[flag+'_rate'] = sum(r.get(flag)=='True' for r in group)/len(group)
        for column in ('generation_seconds','response_seconds','evaluation_seconds','ai_calls','amap_calls',
                       'tavily_calls','input_tokens','output_tokens','matched_rate','duplicate_count',
                       'overlap_count','traffic_conflicts','hard_conflicts','valid_places'):
            values = [float(r[column]) for r in group if r.get(column) not in (None,'')]
            if values:
                out.update({column+'_n':len(values), column+'_mean':statistics.mean(values),
                            column+'_median':statistics.median(values),column+'_min':min(values),column+'_max':max(values)})
        summaries.append(out)
    write_csv(path/'summary.csv', summaries)
    print(path/'summary.csv')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory')
    main(parser.parse_args().directory)
