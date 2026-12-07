package edu.kit.vaft;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;

/**
 * The self-describing log format (read by scripts/vaft_common.py):
 * <pre>
 * # vaft_log_format=1
 * # type=SAMPLING                      settings of the run, one "# key=value" line each
 * # alpha=0.0005
 * # ...
 * uppaal_project	time_ms	features	query	runs_successful	...   column names, tab separated
 * BreakIn_random_1.xml	44	BreakIn,Door,FrontDoor	Pr[t&lt;=1000](&lt;&gt;top_event.Goal)	8	...
 * ...
 * # finished=2026-12-01T11:30:00       only present if the run completed
 * # uppaal_projects=20
 * </pre>
 * One row per query of an UPPAAL project; the rows of one UPPAAL project are written together. An UPPAAL project
 * without any result gets one row with empty query columns. Empty cells mean "no value" (e.g. no histogram when
 * no run was successful). features is empty for the comparison.
 */
public final class ResultLog {

    public static final String FORMAT_VERSION = "1";

    public static final List<String> COLUMNS = List.of(
            "uppaal_project", "time_ms", "features",
            "query", "runs_successful", "runs_total", "probability_lower", "probability_upper", "confidence",
            "histogram_start", "histogram_stop", "mean", "histogram_steps", "histogram_counts");

    /** One probability query result, all values as printed by UPPAAL; null for "no value". */
    public record QueryResult(String query, String runsSuccessful, String runsTotal, String probabilityLower,
                              String probabilityUpper, String confidence, String histogramStart,
                              String histogramStop, String mean, String histogramSteps, String histogramCounts) {

        List<String> cells() {
            return Arrays.asList(query, runsSuccessful, runsTotal, probabilityLower, probabilityUpper, confidence,
                    histogramStart, histogramStop, mean, histogramSteps, histogramCounts);
        }
    }

    private ResultLog() {
    }

    /** "# vaft_log_format=1" and one "# key=value" line per setting. */
    public static String settingsHeader(Map<String, Object> settings) {
        StringBuilder header = new StringBuilder("# vaft_log_format=" + FORMAT_VERSION + "\n");
        settings.forEach((key, value) -> header.append("# ").append(key).append('=').append(clean(value)).append('\n'));
        return header.toString();
    }

    /** Settings header and column names. */
    public static String header(Map<String, Object> settings) {
        return settingsHeader(settings) + String.join("\t", COLUMNS) + "\n";
    }

    /** The rows of one UPPAAL project. */
    public static String rows(String uppaalProject, long timeMs, String features, List<QueryResult> results) {
        List<String> start = List.of(uppaalProject, Long.toString(timeMs), features == null ? "" : features);
        StringBuilder rows = new StringBuilder();
        if (results.isEmpty()) {
            List<String> cells = new ArrayList<>(start);
            while (cells.size() < COLUMNS.size()) {
                cells.add("");
            }
            appendRow(rows, cells);
        }
        for (QueryResult result : results) {
            List<String> cells = new ArrayList<>(start);
            cells.addAll(result.cells());
            appendRow(rows, cells);
        }
        return rows.toString();
    }

    public static String footer(int uppaalProjects) {
        return "# finished=" + LocalDateTime.now() + "\n# uppaal_projects=" + uppaalProjects + "\n";
    }

    private static void appendRow(StringBuilder rows, List<String> cells) {
        for (int i = 0; i < cells.size(); i++) {
            if (i > 0) {
                rows.append('\t');
            }
            rows.append(clean(cells.get(i)));
        }
        rows.append('\n');
    }

    /** No tabs or line breaks inside a cell or setting. */
    private static String clean(Object value) {
        return value == null ? "" : value.toString().replaceAll("[\\t\\r\\n]+", " ").strip();
    }
}
