package org.srac.adapter.capella;

import static org.junit.Assert.*;
import java.lang.reflect.Method;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.HexFormat;
import org.junit.Test;
import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.*;
import org.eclipse.emf.ecore.impl.DynamicEObjectImpl;
import org.eclipse.emf.ecore.resource.impl.*;

public class ExportTest {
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
}
