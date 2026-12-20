package org.srac.adapter.capella;

import static org.junit.Assert.*;
import java.io.IOException;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.HexFormat;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.*;
import org.eclipse.emf.ecore.impl.DynamicEObjectImpl;
import org.eclipse.emf.ecore.resource.impl.*;

public class ExportTest {
    @Rule public TemporaryFolder temp = new TemporaryFolder();

    @Test public void exportPreservesUnresolvedProxyAndSeparateManifest() throws Exception {
        EcoreFactory f = EcoreFactory.eINSTANCE;
        EPackage pkg = f.createEPackage();
        pkg.setName("sample"); pkg.setNsURI("urn:srac:test"); pkg.setNsPrefix("sample");
        EClass type = f.createEClass(); type.setName("Component"); pkg.getEClassifiers().add(type);
        EReference links = f.createEReference();
        links.setName("links"); links.setEType(type); links.setUpperBound(-1);
        type.getEStructuralFeatures().add(links);
        EObject source = new DynamicEObjectImpl(type);
        EObject proxy = new DynamicEObjectImpl(type);
        ((InternalEObject) proxy).eSetProxyURI(URI.createURI("missing.capella#target"));
        @SuppressWarnings("unchecked")
        java.util.List<EObject> targets = (java.util.List<EObject>) source.eGet(links);
        targets.add(proxy);
        int[] loads = {0};
        ResourceSetImpl set = new ResourceSetImpl() {
            @Override public org.eclipse.emf.ecore.resource.Resource getResource(URI uri, boolean demand) {
                if (demand) loads[0]++;
                return super.getResource(uri, false);
            }
        };
        ResourceImpl resource = new ResourceImpl(URI.createURI("sample.capella")) {
            @Override public boolean isLoaded() { return true; }
        };
        set.getResources().add(resource); resource.getContents().add(source);
        Path dir = Files.createTempDirectory("srac-capella-test");
        Path evidence = dir.resolve("manifest.json");
        Path manifest = dir.resolve("manifest.json.manifest.json");
        try {
            Method export = ExportCapellaEvidenceHandler.class.getDeclaredMethod("export", EObject.class, Path.class);
            export.setAccessible(true);
            export.invoke(new ExportCapellaEvidenceHandler(), source, evidence);
            String json = Files.readString(evidence);
            assertTrue(json.contains("srac-capella-evidence/v1"));
            assertTrue(json.contains("missing.capella#target"));
            assertEquals(0, loads[0]);
            assertEquals(1, set.getResources().size());
            assertTrue(proxy.eIsProxy());
            byte[] bytes = Files.readAllBytes(evidence);
            String digest = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
            String integrity = Files.readString(manifest);
            assertTrue(integrity.contains(digest));
            assertTrue(integrity.contains("\"sizeBytes\":" + bytes.length));
            assertSame(proxy, ((org.eclipse.emf.ecore.util.InternalEList<?>) targets).basicGet(0));
        } finally {
            Files.deleteIfExists(manifest); Files.deleteIfExists(evidence); Files.deleteIfExists(dir);
        }
    }

    @Test public void exportKeepsTheSelectedObjectWhenDiagramResourcesWouldExhaustTheLimit() throws Exception {
        EObject selected = numericModel(1.25d, 2.5f);
        var semanticResource = selected.eResource();
        var type = selected.eClass();
        semanticResource.getContents().add(0, new DynamicEObjectImpl(type));
        semanticResource.getContents().add(0, new DynamicEObjectImpl(type));

        var diagram = new ResourceImpl(URI.createURI("sample.aird")) {
            @Override public boolean isLoaded() { return true; }
        };
        diagram.getContents().add(new DynamicEObjectImpl(type));
        diagram.getContents().add(new DynamicEObjectImpl(type));
        var set = new ResourceSetImpl();
        set.getResources().add(diagram);
        set.getResources().add(semanticResource);

        Path evidence = temp.getRoot().toPath().resolve("evidence.json");
        Method export = ExportCapellaEvidenceHandler.class.getDeclaredMethod("export", EObject.class, Path.class,
                int.class);
        export.setAccessible(true);
        export.invoke(new ExportCapellaEvidenceHandler(), selected, evidence, 2);
        String selectedUri = org.eclipse.emf.ecore.util.EcoreUtil.getURI(selected).toString();
        String json = Files.readString(evidence);
        assertTrue(json.contains("\"selectedElementUri\":\"" + selectedUri + "\""));
        String selectedRecord = "\"artifactUri\":\"" + selectedUri + "\"";
        assertTrue(json.contains(selectedRecord));
        assertEquals(json.indexOf(selectedRecord), json.lastIndexOf(selectedRecord));
        assertTrue(json.contains("\"status\":\"truncated\""));
        assertTrue(json.contains("\"inspectedResourceCount\":2"));
        assertTrue(json.contains("\"loadedResourceCount\":2"));
        assertTrue(json.contains("\"exportedObjectCount\":2"));
        assertFalse(json.contains("\"artifactUri\":\"sample.aird#"));
        assertManifestMatches(evidence, evidence.resolveSibling("evidence.json.manifest.json"));
    }

    @Test public void exportReplacesEvidenceAndManifestTogether() throws Exception {
        EObject source = numericModel(1.25d, 2.5f);
        Path evidence = temp.getRoot().toPath().resolve("evidence.json");
        Path manifest = temp.getRoot().toPath().resolve("evidence.json.manifest.json");
        export(source, evidence);
        String firstManifest = Files.readString(manifest);
        assertManifestMatches(evidence, manifest);

        EAttribute reading = (EAttribute) source.eClass().getEStructuralFeature("reading");
        source.eSet(reading, 3.75d);
        export(source, evidence);
        assertTrue(Files.readString(evidence).contains("\"reading\":3.75"));
        assertNotEquals(firstManifest, Files.readString(manifest));
        assertManifestMatches(evidence, manifest);
        try (var files = Files.list(temp.getRoot().toPath())) {
            assertEquals(2, files.count());
        }
    }

    @Test public void exportLeavesPreviousEvidenceIntactWhenManifestDestinationCannotBeReplaced() throws Exception {
        Path evidence = temp.getRoot().toPath().resolve("evidence.json");
        Path manifest = temp.getRoot().toPath().resolve("evidence.json.manifest.json");
        EObject source = numericModel(1.25d, 2.5f);
        export(source, evidence);
        byte[] previous = Files.readAllBytes(evidence);
        Path savedManifest = Files.move(manifest, manifest.resolveSibling("previous-manifest.json"));
        Files.createDirectory(manifest);

        assertThrows(IOException.class, () -> export(numericModel(3.75d, 4.5f), evidence));
        assertArrayEquals(previous, Files.readAllBytes(evidence));
        assertManifestMatches(evidence, savedManifest);
        assertTrue(Files.isDirectory(manifest));
    }

    @Test public void exportQuotesOnlyNonFiniteFloatingPointValues() throws Exception {
        Path evidence = temp.getRoot().toPath().resolve("evidence.json");
        export(numericModel(Double.NaN, Float.POSITIVE_INFINITY), evidence);
        String json = Files.readString(evidence);
        assertTrue(json.contains("\"reading\":\"NaN\""));
        assertTrue(json.contains("\"limit\":\"Infinity\""));

        export(numericModel(Double.NEGATIVE_INFINITY, 2.5f), evidence);
        json = Files.readString(evidence);
        assertTrue(json.contains("\"reading\":\"-Infinity\""));
        assertTrue(json.contains("\"limit\":2.5"));
    }

    @Test public void selectionUsesTheSiriusSemanticTargetWithoutResolvingProxies() {
        EObject semantic = numericModel(1.25d, 2.5f);
        EcoreFactory factory = EcoreFactory.eINSTANCE;
        EPackage sirius = factory.createEPackage();
        sirius.setNsURI("http://www.eclipse.org/sirius/1.1.0");
        EClass decorator = factory.createEClass();
        decorator.setName("DSemanticDecorator");
        sirius.getEClassifiers().add(decorator);
        EReference target = factory.createEReference();
        target.setName("target");
        target.setEType(EcorePackage.Literals.EOBJECT);
        decorator.getEStructuralFeatures().add(target);
        EObject representation = new DynamicEObjectImpl(decorator);
        representation.eSet(target, semantic);
        assertSame(semantic, ExportCapellaEvidenceHandler.semanticSelection(representation));
        assertSame(semantic, ExportCapellaEvidenceHandler.semanticSelection(semantic));

        EObject proxy = new DynamicEObjectImpl(semantic.eClass());
        ((InternalEObject) proxy).eSetProxyURI(URI.createURI("unloaded.capella#component"));
        representation.eSet(target, proxy);
        assertNull(ExportCapellaEvidenceHandler.semanticSelection(representation));
        assertTrue(proxy.eIsProxy());
    }

    private static EObject numericModel(double reading, float limit) {
        EcoreFactory factory = EcoreFactory.eINSTANCE;
        EPackage model = factory.createEPackage();
        model.setName("sample");
        model.setNsURI("urn:srac:numeric-test");
        EClass type = factory.createEClass();
        type.setName("Measurement");
        model.getEClassifiers().add(type);
        EAttribute readingAttribute = factory.createEAttribute();
        readingAttribute.setName("reading");
        readingAttribute.setEType(EcorePackage.Literals.EDOUBLE);
        type.getEStructuralFeatures().add(readingAttribute);
        EAttribute limitAttribute = factory.createEAttribute();
        limitAttribute.setName("limit");
        limitAttribute.setEType(EcorePackage.Literals.EFLOAT);
        type.getEStructuralFeatures().add(limitAttribute);
        EObject source = new DynamicEObjectImpl(type);
        source.eSet(readingAttribute, reading);
        source.eSet(limitAttribute, limit);
        var resource = new ResourceImpl(URI.createURI("sample.capella")) {
            @Override public boolean isLoaded() { return true; }
        };
        resource.getContents().add(source);
        return source;
    }

    private static void export(EObject source, Path evidence) throws Exception {
        Method export = ExportCapellaEvidenceHandler.class.getDeclaredMethod("export", EObject.class, Path.class);
        export.setAccessible(true);
        try {
            export.invoke(new ExportCapellaEvidenceHandler(), source, evidence);
        } catch (InvocationTargetException failure) {
            if (failure.getCause() instanceof IOException ioFailure) {
                throw ioFailure;
            }
            throw failure;
        }
    }

    private static void assertManifestMatches(Path evidence, Path manifest) throws Exception {
        byte[] bytes = Files.readAllBytes(evidence);
        String digest = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        String integrity = Files.readString(manifest);
        assertTrue(integrity.contains("\"path\":\"" + evidence.getFileName() + "\""));
        assertTrue(integrity.contains("\"sha256\":\"" + digest + "\""));
        assertTrue(integrity.contains("\"sizeBytes\":" + bytes.length));
    }
}
