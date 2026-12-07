package edu.kit.vaft;

import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletionService;
import java.util.concurrent.ExecutorCompletionService;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;

import de.ovgu.featureide.fm.core.configuration.Configuration;

/**
 * Creates one UPPAAL project per configuration of a VAFT, runs UPPAAL (verifyta) on UPPAAL projects and writes
 * the parsed results into a self-describing log file (see {@link ResultLog}).
 */
public class VAFTSampler {

    public static final List<String> PROJECT_NAMES = List.of("BreakIn", "Pipeline", "BodyComfortSystem");

    /** Automata with an additional disruption query, per project (BreakIn and Pipeline: top event only). */
    private static final Map<String, List<String>> TRACKED_AUTOMATA = Map.of(
            "BreakIn", List.of(),
            "Pipeline", List.of(),
            "BodyComfortSystem", List.of(
                    "FP_faulty", "LED_AS_fails", "LED_FP_fails", "LED_CLS_fails", "LED_PW_fails", "LED_EM_fails",
                    "LED_H_fails", "EM_breaks", "locks_faulty", "closewindow", "stealkey", "getpersonincar",
                    "entercar", "tamperwithcontrols", "changemirrors", "changewindows", "lockcar"));

    /**
     * Options passed to verifyta.
     *
     * @param alpha             level of significance (verifyta --alpha), as written on the command line
     * @param epsilon           width of the confidence interval (verifyta --epsilon), as written on the command line
     * @param uppaalSeed        random seed of the UPPAAL simulations (verifyta --seed)
     * @param histogramBarWidth verifyta --histogram-bar-width
     * @param queryIndex        only verify this query (verifyta --query-index), null for all queries
     */
    public record VerifytaSettings(String alpha, String epsilon, long uppaalSeed, int histogramBarWidth,
                                   Integer queryIndex) {

        List<String> toOptions() {
            List<String> options = new ArrayList<>(List.of(
                    "--alpha", alpha,
                    "--epsilon", epsilon,
                    "--seed", Long.toString(uppaalSeed),
                    "--histogram-bar-width", Integer.toString(histogramBarWidth)));
            if (queryIndex != null) {
                options.addAll(List.of("--query-index", queryIndex.toString()));
            }
            return options;
        }
    }

    private final Path verifyta;
    private final String licenseKey;
    private final List<String> verifytaOptions;
    private final int threads;

    public VAFTSampler(Path uppaalBinFolder, String licenseKey, VerifytaSettings settings, int threads) {
        this.verifyta = verifytaIn(uppaalBinFolder);
        this.licenseKey = licenseKey;
        this.verifytaOptions = settings.toOptions();
        this.threads = threads;
    }

    /** verifyta.exe on Windows, verifyta on Linux and macOS. */
    static Path verifytaIn(Path uppaalBinFolder) {
        Path exe = uppaalBinFolder.resolve("verifyta.exe");
        return Files.isRegularFile(exe) ? exe : uppaalBinFolder.resolve("verifyta");
    }

    // -----------------------------------------------------------------------------------------------------------------
    // Creating UPPAAL projects
    // -----------------------------------------------------------------------------------------------------------------

    /**
     * Writes one UPPAAL project per configuration of &lt;unsampledFolder&gt;/&lt;projectName&gt;_sample.xml into the
     * output folder, named &lt;projectName&gt;_random_&lt;n&gt;.xml.
     *
     * @return file name of every written UPPAAL project -> its configuration, in the order of the configurations
     */
    public static Map<String, Configuration> createUPPAALProjects(Path unsampledFolder, Path outputFolder,
                                                                  String projectName, List<Configuration> configurations,
                                                                  int timeBound) throws IOException {
        UPPAALReader uppaalReader = new UPPAALReader(unsampledFolder.resolve(projectName + "_sample.xml").toFile());
        List<String> queries = queries(projectName, timeBound);

        Files.createDirectories(outputFolder);
        Map<String, Configuration> uppaalProjects = new LinkedHashMap<>();
        for (int i = 0; i < configurations.size(); i++) {
            uppaalReader.setupFeatures(configurations.get(i));
            uppaalReader.setQueries(queries);

            String fileName = projectName + "_random_" + (i + 1) + ".xml";
            uppaalReader.saveProjectTo(outputFolder, fileName);
            uppaalProjects.put(fileName, configurations.get(i));
        }

        System.out.println("[+] Created " + uppaalProjects.size() + " UPPAAL projects for project " + projectName);
        return uppaalProjects;
    }

    /**
     * The existing UPPAAL projects &lt;projectName&gt;_random_&lt;n&gt;.xml of a folder, ordered by n, with the
     * configuration each one was created with (read from the configuration comment in the file).
     *
     * @throws IOException if there are no such projects or a configuration cannot be identified
     */
    public static Map<String, Configuration> readUPPAALProjects(Path folder, String projectName,
                                                                List<Configuration> allConfigurations)
            throws IOException {
        Pattern namePattern = Pattern.compile(Pattern.quote(projectName) + "_random_(\\d+)\\.xml");
        List<Path> files;
        try (Stream<Path> stream = Files.list(folder)) {
            files = stream.filter(file -> namePattern.matcher(file.getFileName().toString()).matches())
                    .sorted(Comparator.comparingLong(file -> {
                        Matcher matcher = namePattern.matcher(file.getFileName().toString());
                        matcher.matches();
                        return Long.parseLong(matcher.group(1));
                    }))
                    .toList();
        }
        if (files.isEmpty()) {
            throw new IOException("No UPPAAL projects " + projectName + "_random_<n>.xml in " + folder.toAbsolutePath());
        }

        Map<Set<String>, Configuration> byComment = Configurations.byConfigurationComment(allConfigurations);
        Map<String, Configuration> uppaalProjects = new LinkedHashMap<>();
        for (Path file : files) {
            String comment = new UPPAALReader(file.toFile()).getConfigurationComment();
            if (comment == null) {
                throw new IOException(file + " has no configuration comment in its feature activations");
            }
            Set<String> key = Configurations.commentKey(comment);
            if (!byComment.containsKey(key)) {
                throw new IOException(file + " is not a valid configuration of the feature model: " + key);
            }
            Configuration configuration = byComment.get(key);
            if (configuration == null) {
                throw new IOException(file + ": the configuration comment " + key
                        + " matches several configurations of the feature model");
            }
            uppaalProjects.put(file.getFileName().toString(), configuration);
        }
        System.out.println("[+] Found " + uppaalProjects.size() + " existing UPPAAL projects for project " + projectName);
        return uppaalProjects;
    }

    static List<String> queries(String projectName, int timeBound) {
        List<String> trackedAutomata = TRACKED_AUTOMATA.get(projectName);
        if (trackedAutomata == null) {
            throw new IllegalArgumentException("Unknown project name " + projectName);
        }
        List<String> queries = new ArrayList<>();
        queries.add("Pr[t<=" + timeBound + "](<>top_event.Goal)");
        trackedAutomata.forEach(automaton -> queries.add("Pr[t<=" + timeBound + "](<>" + automaton + ".Disr)"));
        return queries;
    }

    // -----------------------------------------------------------------------------------------------------------------
    // Running UPPAAL
    // -----------------------------------------------------------------------------------------------------------------

    /**
     * Runs the UPPAAL projects in parallel and appends the result of each one to the log file as soon as it is done.
     * The configuration is written to the log file if it is not null. The license is renewed before every run.
     * The settings are written to the head of the log file.
     */
    public void runUPPAALProjects(Path folder, Map<String, Configuration> projects, Path logFile,
                                  Map<String, Object> settings) throws Exception {
        ThreadFactory daemonThreadFactory = runnable -> {
            Thread thread = new Thread(runnable);
            thread.setDaemon(true); // daemon threads die with the main process
            thread.setName("UPPAAL-Worker-" + thread.threadId());
            return thread;
        };
        ExecutorService executor = Executors.newFixedThreadPool(threads, daemonThreadFactory);
        CompletionService<String> completionService = new ExecutorCompletionService<>(executor);

        // Clean up on Ctrl+C / kill
        Thread shutdownHook = new Thread(() -> {
            System.out.println("\n[*] Shutting down executor...");
            executor.shutdownNow();
        });
        Runtime.getRuntime().addShutdownHook(shutdownHook);

        int total = projects.size();
        System.out.println("[*] Starting parallel execution with " + threads + " threads for " + total + " projects");
        for (Map.Entry<String, Configuration> project : projects.entrySet()) {
            completionService.submit(() -> {
                renewLicense();
                return runUPPAALProject(folder.resolve(project.getKey()), project.getValue());
            });
        }

        Files.createDirectories(logFile.toAbsolutePath().getParent());
        try (BufferedWriter writer = Files.newBufferedWriter(logFile, StandardCharsets.UTF_8)) {
            writer.append(ResultLog.header(settings));
            writer.flush();
            for (int i = 0; i < total; i++) {
                writer.append(completionService.take().get());
                writer.flush();
                System.out.printf("[*] Progress: %d/%d (%.1f%%)%n", i + 1, total, ((i + 1) * 100.0) / total);
            }
            writer.append(ResultLog.footer(total));
            System.out.println("[*] ### File written to " + logFile);
        } finally {
            executor.shutdown();
            if (!executor.awaitTermination(60, TimeUnit.MINUTES)) {
                executor.shutdownNow();
            }
            Runtime.getRuntime().removeShutdownHook(shutdownHook);
        }
    }

    private void renewLicense() throws Exception {
        Process process = new ProcessBuilder(verifyta.toString(), "--lease", "168", "--key", licenseKey)
                .redirectErrorStream(true).start();
        String result = new String(process.getInputStream().readAllBytes());
        int exitCode = process.waitFor();
        System.out.println("[*] Renewing license with result " + result.replace("\r", "").replace("\n", "")
                + (exitCode != 0 ? " (exit code " + exitCode + ")" : ""));
    }

    /** The verifyta command for one UPPAAL project. */
    public List<String> command(Path uppaalProject) {
        List<String> command = new ArrayList<>();
        command.add(verifyta.toString());
        command.addAll(verifytaOptions);
        command.add(uppaalProject.toString());
        return command;
    }

    /** Dry run: prints what {@link #runUPPAALProjects} would run, without running UPPAAL. */
    public void printRun(Path folder, Map<String, Configuration> projects, Path logFile) {
        System.out.println("[dry run] Would run " + projects.size() + " UPPAAL projects of " + folder + " with "
                + threads + " threads, log file " + logFile);
        projects.keySet().stream().findFirst().ifPresent(first ->
                System.out.println("[dry run] Command, e.g.: " + String.join(" ", command(folder.resolve(first)))));
    }

    /** All UPPAAL projects (*.xml) of a folder, in file name order, without configurations. */
    public static Map<String, Configuration> listFolder(Path folder) throws IOException {
        Map<String, Configuration> projects = new LinkedHashMap<>();
        try (Stream<Path> stream = Files.list(folder)) {
            stream.map(file -> file.getFileName().toString()).filter(name -> name.endsWith(".xml")).sorted()
                    .forEach(name -> projects.put(name, null));
        }
        if (projects.isEmpty()) {
            throw new IOException("No UPPAAL projects (*.xml) in " + folder.toAbsolutePath());
        }
        return projects;
    }

    private String runUPPAALProject(Path uppaalProject, Configuration configuration) throws Exception {
        ProcessBuilder processBuilder = new ProcessBuilder(command(uppaalProject)).redirectErrorStream(true);
        String name = uppaalProject.getFileName().toString();
        System.out.println("[*] Running Project " + name);

        long startTime = System.nanoTime();
        Process process = processBuilder.start();
        String processResult = new String(process.getInputStream().readAllBytes());
        int exitCode = process.waitFor();
        long durationMs = (System.nanoTime() - startTime) / 1_000_000;
        System.out.println("[*] Finished project " + name + " -> Execution time: " + (durationMs / 1000) + " s");
        if (exitCode != 0) {
            System.err.println("[!] verifyta exited with code " + exitCode + " for " + name + ":\n" + processResult);
        }

        String features = configuration == null ? "" : Configurations.toLine(configuration);
        return ResultLog.rows(name, durationMs, features, parseProcessResults(processResult));
    }

    /**
     * The results of the probability queries in the verifyta output. Per query, verifyta prints a line starting
     * with "Verifying", the query in the next line, the runs and the probability interval three lines below
     * ("(8/1000 runs) Pr(...) in [0.003,0.013] (95% CI)") and, if there were successful runs, the histogram
     * in the line after that ("... [6,909] mean=270.2 steps=5: 6 4 8 8 4").
     */
    static List<ResultLog.QueryResult> parseProcessResults(String processResult) {
        String[] lines = processResult.replace("\r", "").split("\n");
        List<ResultLog.QueryResult> results = new ArrayList<>();

        for (int i = 0; i < lines.length; i++) {
            if (!lines[i].startsWith("Verifying")) {
                continue;
            }
            String queryLine = lines[i + 1];
            if (!queryLine.contains("Pr")) {
                System.out.println("[!] Unsupported query, only Pr queries are parsed: " + queryLine.trim());
                continue;
            }

            try {
                String query = queryLine.substring(queryLine.indexOf("Pr")).strip();
                if (query.endsWith(":")) {
                    query = query.substring(0, query.length() - 1).strip();
                }

                String runs = lines[i + 3];
                String runCounts = runs.substring(runs.indexOf('(') + 1, runs.indexOf(')')).replace("runs", "");
                String runsSuccessful = runCounts.substring(0, runCounts.indexOf('/')).strip();
                String runsTotal = runCounts.substring(runCounts.indexOf('/') + 1).strip();
                String[] probability = runs.substring(runs.indexOf('[') + 1, runs.indexOf(']')).split(",");
                String confidence = runs.substring(runs.lastIndexOf('(') + 1, runs.lastIndexOf(')')).strip();

                String histogramStart = null, histogramStop = null, mean = null, steps = null, counts = null;
                if (Integer.parseInt(runsSuccessful) > 0) {
                    String values = lines[i + 4];
                    String[] bounds = values.substring(values.indexOf('[') + 1, values.indexOf(']')).split(",");
                    histogramStart = bounds[0].strip();
                    histogramStop = bounds[1].strip();
                    mean = values.substring(values.indexOf("mean=") + 5, values.indexOf("steps") - 1).strip();
                    steps = values.substring(values.indexOf("steps=") + 6, values.indexOf(':')).strip();
                    counts = values.substring(values.indexOf(':') + 1).strip();
                }

                results.add(new ResultLog.QueryResult(query, runsSuccessful, runsTotal, probability[0].strip(),
                        probability[1].strip(), confidence, histogramStart, histogramStop, mean, steps, counts));
                i += 4;
            } catch (RuntimeException e) {
                System.err.println("[!] Crashed while parsing process result with Exception: " + e.getMessage()
                        + "\n" + processResult);
                throw e;
            }
        }
        return results;
    }
}
