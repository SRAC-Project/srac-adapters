package org.srac.adapter.capella.smoke;

import java.lang.reflect.Method;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import org.eclipse.core.runtime.Platform;
import org.eclipse.equinox.app.*;
import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.*;
import org.eclipse.emf.ecore.resource.*;
import org.eclipse.emf.ecore.resource.impl.ResourceSetImpl;
import org.osgi.framework.Bundle;

/** Runs only in a disposable Capella installation; never shipped in the feature. */
public final class InstallationCheck implements IApplication {
    public Object start(IApplicationContext context) throws Exception {
        Path model = Path.of(System.getProperty("srac.sample")).toAbsolutePath();
        Path output = Path.of(System.getProperty("srac.results")).toAbsolutePath();
        Files.createDirectories(output);
        Map<Path, String> before = hashes(model.getParent());
        Bundle adapter = Platform.getBundle("org.srac.adapter.capella");
        require(adapter != null, "Adapter bundle absent");
        Class<?> handler = adapter.loadClass("org.srac.adapter.capella.ExportCapellaEvidenceHandler");
        require(Platform.getExtensionRegistry().getConfigurationElementsFor("org.eclipse.ui.commands").length > 0,
                "Workbench command registry unavailable");
        boolean command = Arrays.stream(Platform.getExtensionRegistry().getConfigurationElementsFor("org.eclipse.ui.commands"))
            .anyMatch(e -> "org.srac.adapter.capella.export".equals(e.getAttribute("id")));
        require(command, "SRAC export command absent");
        boolean menu = Arrays.stream(Platform.getExtensionRegistry().getConfigurationElementsFor("org.eclipse.ui.menus"))
            .anyMatch(e -> "org.srac.adapter.capella".equals(e.getContributor().getName()));
        require(menu, "SRAC menu contribution absent");
        ResourceSet set = new ResourceSetImpl();
        Resource resource = set.getResource(URI.createFileURI(model.toString()), true);
        require(resource.isLoaded() && !resource.getContents().isEmpty(), "Sample failed to load");
        require(resource.getErrors().isEmpty(), "Sample load errors: " + resource.getErrors());
        int loadedBefore = set.getResources().size();
        Method export = handler.getDeclaredMethod("export", EObject.class, Path.class);
        export.setAccessible(true);
        Path evidence = output.resolve("manifest.json");
        export.invoke(handler.getConstructor().newInstance(), resource.getContents().get(0), evidence);
        String json = Files.readString(evidence);
        require(json.contains("srac-capella-evidence/v1"), "Evidence profile absent");
        for (String type : List.of("SystemEngineering", "SystemAnalysis", "LogicalArchitecture", "PhysicalArchitecture"))
            require(json.contains("\"type\":\"" + type + "\""), "Architecture absent: " + type);
        String integrity = Files.readString(output.resolve("manifest.json.manifest.json"));
        require(integrity.contains(hash(evidence)), "Evidence hash mismatch");
        require(set.getResources().size() == loadedBefore, "Export changed the resource set");
        require(before.equals(hashes(model.getParent())), "Sample files changed");
        String report = "PASS: Capella product installation and runtime export\n"
            + "Adapter version: " + adapter.getVersion() + "\n"
            + "Java: " + System.getProperty("java.version") + "\n"
            + "OS: " + System.getProperty("os.name") + "\n"
            + "Model: " + model.getFileName() + "\n"
            + "Loaded resources: " + loadedBefore + "\n"
            + "Command and menu registered; architecture evidence present; SHA-256 verified; source files unchanged.\n"
            + "Scope: automated product/runtime check; native save-dialog and interactive diagram selection not exercised.\n";
        Files.writeString(output.resolve("installation-result.txt"), report);
        System.out.println(report);
        return EXIT_OK;
    }
    public void stop() {}
    private static void require(boolean value, String message) { if (!value) throw new IllegalStateException(message); }
    private static String hash(Path path) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(path)));
    }
    private static Map<Path,String> hashes(Path folder) throws Exception {
        Map<Path,String> result = new TreeMap<>();
        try (var paths = Files.walk(folder)) {
            for (Path p : paths.filter(Files::isRegularFile).toList()) result.put(folder.relativize(p), hash(p));
        }
        return result;
    }
}
