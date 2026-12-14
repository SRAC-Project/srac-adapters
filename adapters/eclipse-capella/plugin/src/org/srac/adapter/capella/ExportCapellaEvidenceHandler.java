package org.srac.adapter.capella;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.eclipse.core.commands.AbstractHandler;
import org.eclipse.core.commands.ExecutionEvent;
import org.eclipse.core.commands.ExecutionException;
import org.eclipse.emf.common.util.TreeIterator;
import org.eclipse.emf.ecore.EAttribute;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import org.eclipse.emf.ecore.resource.Resource;
import org.eclipse.emf.ecore.resource.ResourceSet;
import org.eclipse.emf.ecore.util.EcoreUtil;
import org.eclipse.emf.ecore.util.InternalEList;
import org.eclipse.jface.dialogs.MessageDialog;
import org.eclipse.swt.widgets.FileDialog;
import org.eclipse.swt.widgets.Shell;
import org.eclipse.ui.handlers.HandlerUtil;

/**
 * Read-only exporter for the currently loaded EMF resource set in Capella.
 * The exporter transports source-authored values; it never creates a safety decision.
 */
public final class ExportCapellaEvidenceHandler extends AbstractHandler {
    private static final String PROFILE = "srac-capella-evidence/v1";
    private static final int MAX_OBJECTS = 100_000;

    @Override
    public Object execute(ExecutionEvent event) throws ExecutionException {
        Shell shell = HandlerUtil.getActiveShell(event);
        Object selected = firstSelectedElement(event);
        if (!(selected instanceof EObject)) {
            MessageDialog.openInformation(shell, "SRAC Capella Export",
                    "Select a semantic model element in the Capella Model Explorer or a diagram, then retry.");
            return null;
        }

        EObject selectedObject = (EObject) selected;
        Resource selectedResource = selectedObject.eResource();
        if (selectedResource == null) {
            MessageDialog.openError(shell, "SRAC Capella Export",
                    "The selected model element is not attached to a loaded EMF resource.");
            return null;
        }

        FileDialog dialog = new FileDialog(shell, org.eclipse.swt.SWT.SAVE);
        dialog.setText("Export SRAC Capella evidence");
        dialog.setFileName("srac-capella-evidence.json");
        dialog.setFilterExtensions(new String[] { "*.json" });
        dialog.setFilterNames(new String[] { "JSON evidence (*.json)" });
        String selectedPath = dialog.open();
        if (selectedPath == null) {
            return null;
        }

        try {
            ExportResult result = export(selectedObject, Path.of(selectedPath));
            MessageDialog.openInformation(shell, "SRAC Capella Export",
                    "Evidence exported.\nObjects: " + result.objectCount
                    + "\nEvidence: " + result.evidencePath
                    + "\nManifest: " + result.manifestPath
                    + "\n\nCoverage is limited to resources loaded in the active EMF resource set.");
        } catch (IOException | NoSuchAlgorithmException | RuntimeException ex) {
            MessageDialog.openError(shell, "SRAC Capella Export",
                    "Export failed: " + safeMessage(ex));
        }
        return null;
    }

    private Object firstSelectedElement(ExecutionEvent event) {
        org.eclipse.jface.viewers.ISelection selection = HandlerUtil.getCurrentSelection(event);
        if (selection instanceof org.eclipse.jface.viewers.IStructuredSelection) {
            return ((org.eclipse.jface.viewers.IStructuredSelection) selection).getFirstElement();
        }
        return null;
    }

    private ExportResult export(EObject selected, Path evidencePath)
            throws IOException, NoSuchAlgorithmException {
        Resource selectedResource = selected.eResource();
        ResourceSet resourceSet = selectedResource.getResourceSet();
        Set<Resource> resources = new LinkedHashSet<>();
        if (resourceSet != null) {
            resources.addAll(resourceSet.getResources());
        }
        resources.add(selectedResource);

        List<Object> records = new ArrayList<>();
        Set<EObject> visited = Collections.newSetFromMap(new IdentityHashMap<EObject, Boolean>());
        List<Object> resourceInventory = new ArrayList<>();
        boolean truncated = false;
        int loadedResourceCount = 0;

        for (Resource resource : resources) {
            Map<String, Object> resourceInfo = new LinkedHashMap<>();
            resourceInfo.put("uri", resource.getURI() == null ? null : resource.getURI().toString());
            resourceInfo.put("loaded", resource.isLoaded());
            resourceInfo.put("errors", diagnosticMessages(resource.getErrors()));
            resourceInventory.add(resourceInfo);

            if (!resource.isLoaded()) {
                continue;
            }
            loadedResourceCount++;
            for (EObject root : resource.getContents()) {
                if (records.size() >= MAX_OBJECTS) {
                    truncated = true;
                    break;
                }
                appendObject(root, resource, records, visited);
                TreeIterator<EObject> iterator = EcoreUtil.getAllContents(root, false);
                while (iterator.hasNext()) {
                    if (records.size() >= MAX_OBJECTS) {
                        truncated = true;
                        break;
                    }
                    appendObject(iterator.next(), resource, records, visited);
                }
                if (truncated) {
                    break;
                }
            }
            if (truncated) {
                break;
            }
        }

        Map<String, Object> root = new LinkedHashMap<>();
        root.put("profile", PROFILE);
        root.put("profileVersion", "1");
        root.put("generatedAt", Instant.now().toString());
        root.put("sourceSystem", "Eclipse Capella / EMF");
        root.put("sourceModelUri", selectedResource.getURI() == null ? null : selectedResource.getURI().toString());
        root.put("selectedElementUri", EcoreUtil.getURI(selected).toString());
        root.put("selectedElementType", selected.eClass().getName());
        root.put("resourceInventory", resourceInventory);
        root.put("coverage", coverage(resourceInventory.size(), loadedResourceCount, records.size(), truncated));
        root.put("objects", records);

        byte[] evidenceBytes = (toJson(root) + "\n").getBytes(StandardCharsets.UTF_8);
        Path absoluteEvidence = evidencePath.toAbsolutePath().normalize();
        Path parent = absoluteEvidence.getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }
        Files.write(absoluteEvidence, evidenceBytes);

        String digest = sha256(evidenceBytes);
        Map<String, Object> manifest = new LinkedHashMap<>();
        manifest.put("profile", "srac-capella-manifest/v1");
        manifest.put("generatedAt", Instant.now().toString());
        manifest.put("files", List.of(Map.of(
                "path", absoluteEvidence.getFileName().toString(),
                "sha256", digest,
                "sizeBytes", evidenceBytes.length)));
        manifest.put("integrityNote", "Digest detects byte changes; this unsigned manifest does not prove source authenticity or completeness.");
        Path manifestPath = absoluteEvidence.resolveSibling(absoluteEvidence.getFileName() + ".manifest.json");
        Files.writeString(manifestPath, toJson(manifest) + "\n", StandardCharsets.UTF_8);
        return new ExportResult(absoluteEvidence, manifestPath, records.size());
    }

    private void appendObject(EObject object, Resource resource, List<Object> records, Set<EObject> visited) {
        if (!visited.add(object)) {
            return;
        }
        Map<String, Object> record = new LinkedHashMap<>();
        record.put("artifactUri", EcoreUtil.getURI(object).toString());
        record.put("resourceUri", resource.getURI() == null ? null : resource.getURI().toString());
        record.put("sourceId", EcoreUtil.getID(object));
        record.put("type", object.eClass().getName());
        record.put("namespace", object.eClass().getEPackage() == null
                ? null : object.eClass().getEPackage().getNsURI());

        Map<String, Object> attributes = new LinkedHashMap<>();
        for (EAttribute attribute : object.eClass().getEAllAttributes()) {
            if (object.eIsSet(attribute)) {
                attributes.put(attribute.getName(), safeValue(object.eGet(attribute)));
            }
        }
        record.put("attributes", attributes);

        List<Object> references = new ArrayList<>();
        for (EReference reference : object.eClass().getEAllReferences()) {
            if (!object.eIsSet(reference)) {
                continue;
            }
            Object value = object.eGet(reference, false);
            List<String> targets = new ArrayList<>();
            if (value instanceof Iterable<?>) {
                Iterator<?> targetsIterator = value instanceof InternalEList<?>
                        ? ((InternalEList<?>) value).basicIterator() : ((Iterable<?>) value).iterator();
                while (targetsIterator.hasNext()) {
                    Object target = targetsIterator.next();
                    if (target instanceof EObject) {
                        targets.add(EcoreUtil.getURI((EObject) target).toString());
                    }
                }
            } else if (value instanceof EObject) {
                targets.add(EcoreUtil.getURI((EObject) value).toString());
            }
            Map<String, Object> relation = new LinkedHashMap<>();
            relation.put("feature", reference.getName());
            relation.put("containment", reference.isContainment());
            relation.put("many", reference.isMany());
            relation.put("targets", targets);
            references.add(relation);
        }
        record.put("references", references);
        records.add(record);
    }

    private Object safeValue(Object value) {
        if (value == null || value instanceof String || value instanceof Number || value instanceof Boolean) {
            return value;
        }
        if (value instanceof Enum<?>) {
            return ((Enum<?>) value).name();
        }
        if (value instanceof Iterable<?>) {
            List<Object> values = new ArrayList<>();
            for (Object item : (Iterable<?>) value) {
                values.add(safeValue(item));
            }
            return values;
        }
        return String.valueOf(value);
    }

    private List<String> diagnosticMessages(List<org.eclipse.emf.ecore.resource.Resource.Diagnostic> diagnostics) {
        List<String> messages = new ArrayList<>();
        for (org.eclipse.emf.ecore.resource.Resource.Diagnostic diagnostic : diagnostics) {
            messages.add(diagnostic.getMessage());
        }
        return messages;
    }

    private Map<String, Object> coverage(int inspectedResourceCount, int loadedResourceCount, int objectCount, boolean truncated) {
        Map<String, Object> coverage = new LinkedHashMap<>();
        coverage.put("status", truncated ? "truncated" : "loaded-resource-snapshot");
        coverage.put("inspectedResourceCount", inspectedResourceCount);
        coverage.put("loadedResourceCount", loadedResourceCount);
        coverage.put("exportedObjectCount", objectCount);
        coverage.put("objectLimit", MAX_OBJECTS);
        coverage.put("scope", "Resources loaded in the selected EObject's EMF ResourceSet at extraction time.");
        coverage.put("completeModelClaim", false);
        coverage.put("atomicSnapshotClaim", false);
        coverage.put("unloadedResourcesIncluded", false);
        coverage.put("safetyDeterminationPerformed", false);
        return coverage;
    }

    private String toJson(Object value) {
        if (value == null) return "null";
        if (value instanceof String) return quote((String) value);
        if (value instanceof Number || value instanceof Boolean) return String.valueOf(value);
        if (value instanceof Map<?, ?>) {
            StringBuilder out = new StringBuilder("{");
            boolean first = true;
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) value).entrySet()) {
                if (!first) out.append(',');
                first = false;
                out.append(quote(String.valueOf(entry.getKey()))).append(':').append(toJson(entry.getValue()));
            }
            return out.append('}').toString();
        }
        if (value instanceof Iterable<?>) {
            StringBuilder out = new StringBuilder("[");
            boolean first = true;
            for (Object item : (Iterable<?>) value) {
                if (!first) out.append(',');
                first = false;
                out.append(toJson(item));
            }
            return out.append(']').toString();
        }
        return quote(String.valueOf(value));
    }

    private String quote(String value) {
        StringBuilder out = new StringBuilder("\"");
        for (int i = 0; i < value.length(); i++) {
            char ch = value.charAt(i);
            switch (ch) {
                case '"': out.append("\\\""); break;
                case '\\': out.append("\\\\"); break;
                case '\b': out.append("\\b"); break;
                case '\f': out.append("\\f"); break;
                case '\n': out.append("\\n"); break;
                case '\r': out.append("\\r"); break;
                case '\t': out.append("\\t"); break;
                default:
                    if (ch < 0x20) out.append(String.format("\\u%04x", (int) ch));
                    else out.append(ch);
            }
        }
        return out.append('"').toString();
    }

    private String sha256(byte[] bytes) throws NoSuchAlgorithmException {
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(bytes);
        StringBuilder hex = new StringBuilder();
        for (byte b : digest) hex.append(String.format("%02x", b & 0xff));
        return hex.toString();
    }

    private String safeMessage(Exception ex) {
        String message = ex.getMessage();
        return message == null || message.isBlank() ? ex.getClass().getSimpleName() : message;
    }

    private static final class ExportResult {
        private final Path evidencePath;
        private final Path manifestPath;
        private final int objectCount;

        private ExportResult(Path evidencePath, Path manifestPath, int objectCount) {
            this.evidencePath = evidencePath;
            this.manifestPath = manifestPath;
            this.objectCount = objectCount;
        }
    }
}
