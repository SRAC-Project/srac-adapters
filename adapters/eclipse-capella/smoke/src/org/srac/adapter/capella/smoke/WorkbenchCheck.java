package org.srac.adapter.capella.smoke;

import java.io.PrintWriter;
import java.io.StringWriter;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Collection;
import java.util.Map;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.NullProgressMonitor;
import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import org.eclipse.emf.ecore.util.EcoreUtil;
import org.eclipse.jface.viewers.IStructuredSelection;
import org.eclipse.swt.SWT;
import org.eclipse.swt.widgets.Control;
import org.eclipse.swt.widgets.Event;
import org.eclipse.swt.widgets.Menu;
import org.eclipse.swt.widgets.MenuItem;
import org.eclipse.ui.IEditorPart;
import org.eclipse.ui.IStartup;
import org.eclipse.ui.IWorkbenchWindow;
import org.eclipse.ui.PlatformUI;

public final class WorkbenchCheck implements IStartup {
    @Override
    public void earlyStartup() {
        String output = System.getProperty("srac.gui.results");
        if (output != null) {
            PlatformUI.getWorkbench().getDisplay().asyncExec(() -> run(Path.of(output)));
        }
    }

    private void run(Path output) {
        try {
            var bundle = org.eclipse.core.runtime.Platform.getBundle("org.srac.adapter.capella");
            String expectedVersion = System.getenv("SRAC_EXPECTED_CAPELLA_VERSION");
            if (bundle == null || !bundle.getVersion().toString().equals(expectedVersion)) {
                throw new IllegalStateException("Workbench did not load the expected Capella exporter " + expectedVersion);
            }
            Files.writeString(output.resolve("workbench-exporter-version.txt"), bundle.getVersion().toString());
            var workbench = PlatformUI.getWorkbench();
            IWorkbenchWindow window = workbench.getActiveWorkbenchWindow();
            if (window == null) {
                window = workbench.getWorkbenchWindows()[0];
            }
            window.getShell().setActive();
            Path sample = Path.of(System.getProperty("srac.gui.sample"));
            Path aird;
            try (var paths = Files.walk(sample)) {
                aird = paths.filter(path -> path.toString().endsWith(".aird")).sorted().findFirst().orElseThrow();
            }
            Files.writeString(output.resolve("gui-progress.txt"), "Importing " + aird);

            Path projectDir = aird.getParent();
            while (projectDir.startsWith(sample) && !Files.isRegularFile(projectDir.resolve(".project"))) {
                projectDir = projectDir.getParent();
            }
            if (!projectDir.startsWith(sample)) {
                throw new IllegalStateException("Sample does not contain an Eclipse project");
            }
            var monitor = new NullProgressMonitor();
            var workspace = ResourcesPlugin.getWorkspace();
            var description = workspace.loadProjectDescription(
                    new org.eclipse.core.runtime.Path(projectDir.resolve(".project").toString()));
            description.setLocationURI(projectDir.toUri());
            var project = workspace.getRoot().getProject(description.getName());
            if (!project.exists()) {
                project.create(description, monitor);
            }
            project.open(monitor);
            URI sessionUri = URI.createPlatformResourceURI("/" + project.getName() + "/"
                    + projectDir.relativize(aird).toString().replace('\\', '/'), true);

            Class<?> manager = Class.forName("org.eclipse.sirius.business.api.session.SessionManager");
            Object session = call(manager.getField("INSTANCE").get(null), "getSession", sessionUri, monitor);
            if (!Boolean.TRUE.equals(call(session, "isOpen"))) {
                call(session, "open", monitor);
            }
            Class<?> dialect = Class.forName("org.eclipse.sirius.business.api.dialect.DialectManager");
            Collection<?> diagrams = (Collection<?>) call(dialect.getField("INSTANCE").get(null),
                    "getAllRepresentationDescriptors", session);
            Class<?> ui = Class.forName("org.eclipse.sirius.ui.business.api.dialect.DialectUIManager");
            Object uiManager = ui.getField("INSTANCE").get(null);
            Class<?> editPart = Class.forName("org.eclipse.gef.EditPart");
            for (Object descriptor : diagrams) {
                Object representation = call(descriptor, "getRepresentation");
                if (!(representation instanceof EObject diagram)
                        || !diagram.eClass().getEPackage().getNsURI().contains("/sirius/diagram/")) {
                    continue;
                }
                String name = String.valueOf(call(descriptor, "getName"));
                Files.writeString(output.resolve("gui-progress.txt"), "Opening diagram " + name);
                IEditorPart editor;
                try {
                    editor = (IEditorPart) call(uiManager, "openEditor", session, descriptor, monitor);
                } catch (NoSuchMethodException olderSirius) {
                    editor = (IEditorPart) call(uiManager, "openEditor", session, representation, monitor);
                }
                if (editor == null) {
                    continue;
                }
                Object viewer = call(editor, "getDiagramGraphicalViewer");
                Map<?, ?> registry = (Map<?, ?>) call(viewer, "getEditPartRegistry");
                for (Object part : registry.values()) {
                    if (!editPart.isInstance(part)) {
                        continue;
                    }
                    Object view = editPart.getMethod("getModel").invoke(part);
                    if (!(view instanceof EObject notation)) {
                        continue;
                    }
                    EObject diagramElement = reference(notation, "element");
                    if (diagramElement == null || diagramElement == diagram) {
                        continue;
                    }
                    EObject target = reference(diagramElement, "target");
                    if (target == null || target.eResource() == null) {
                        continue;
                    }
                    window.getActivePage().activate(editor);
                    ((Control) call(viewer, "getControl")).setFocus();
                    call(viewer, "select", part);
                    exportSelection(window, editor, part, target, name, output);
                    return;
                }
            }
            throw new IllegalStateException("No selectable semantic node found in the sample diagrams");
        } catch (Throwable failure) {
            report(output, failure);
        }
    }

    private void exportSelection(IWorkbenchWindow window, IEditorPart editor, Object part,
            EObject target, String diagram, Path output) {
        window.getShell().getDisplay().asyncExec(() -> {
            try {
                var selection = window.getSelectionService().getSelection();
                if (window.getActivePage().getActiveEditor() != editor
                        || !(selection instanceof IStructuredSelection structured)
                        || structured.getFirstElement() != part) {
                    throw new IllegalStateException("The workbench did not publish the diagram edit-part selection: "
                            + selection);
                }
                Menu mainMenu = window.getShell().getMenuBar();
                MenuItem srac = findMenu(mainMenu, "SRAC");
                if (srac != null && srac.getMenu() != null) {
                    srac.getMenu().notifyListeners(SWT.Show, new Event());
                }
                MenuItem export = findMenu(mainMenu, "Export SRAC evidence from Capella");
                if (export == null || !export.isEnabled()) {
                    var commandService = window.getService(org.eclipse.ui.commands.ICommandService.class);
                    var command = commandService.getCommand("org.srac.adapter.capella.export");
                    throw new IllegalStateException("SRAC export menu item is "
                            + (export == null ? "missing" : "disabled") + ". Main menu: " + menuNames(mainMenu)
                            + ". SRAC submenu: " + (srac == null ? "missing" : menuNames(srac.getMenu()))
                            + ". Command defined=" + command.isDefined() + ", enabled=" + command.isEnabled());
                }
                var service = window.getService(org.eclipse.ui.commands.ICommandService.class);
                service.getCommand("org.srac.adapter.capella.export").addExecutionListener(
                        new org.eclipse.core.commands.IExecutionListener() {
                            @Override public void preExecute(String commandId,
                                    org.eclipse.core.commands.ExecutionEvent event) {
                                writeStage(output, "Command dispatched by the workbench");
                            }
                            @Override public void postExecuteSuccess(String commandId, Object result) {
                                writeStage(output, "Command returned successfully");
                            }
                            @Override public void postExecuteFailure(String commandId,
                                    org.eclipse.core.commands.ExecutionException failure) {
                                report(output, failure);
                            }
                            @Override public void notHandled(String commandId,
                                    org.eclipse.core.commands.NotHandledException failure) {
                                report(output, failure);
                            }
                        });
                Files.write(output.resolve("selected-element.txt"),
                        java.util.List.of(EcoreUtil.getURI(target).toString(), target.eClass().getName(), diagram,
                                Long.toString(ProcessHandle.current().pid())));

            } catch (Throwable failure) {
                report(output, failure);
            }
        });
    }

    private static EObject reference(EObject object, String name) {
        return object.eClass().getEStructuralFeature(name) instanceof EReference reference
                && object.eGet(reference, false) instanceof EObject value && !value.eIsProxy() ? value : null;
    }

    private static java.util.List<String> menuNames(Menu menu) {
        return menu == null ? java.util.List.of() : java.util.Arrays.stream(menu.getItems())
                .map(item -> item.getText() + (item.isEnabled() ? "" : " (disabled)")).toList();
    }

    private static MenuItem findMenu(Menu menu, String label) {
        if (menu != null) {
            for (MenuItem item : menu.getItems()) {
                if (item.getText().replace("&", "").startsWith(label)) {
                    return item;
                }
                MenuItem nested = findMenu(item.getMenu(), label);
                if (nested != null) {
                    return nested;
                }
            }
        }
        return null;
    }

    private static Object call(Object receiver, String member, Object... args) throws Exception {
        for (Method method : receiver.getClass().getMethods()) {
            if (method.getName().equals(member) && method.getParameterCount() == args.length) {
                var types = method.getParameterTypes();
                boolean matches = true;
                for (int i = 0; i < args.length; i++) {
                    matches &= types[i].isInstance(args[i]);
                }
                if (matches) {
                    method.trySetAccessible();
                    return method.invoke(receiver, args);
                }
            }
        }
        throw new NoSuchMethodException(receiver.getClass().getName() + "." + member);
    }

    private static void writeStage(Path output, String stage) {
        try {
            Files.writeString(output.resolve("menu-command.txt"), stage + System.lineSeparator(),
                    java.nio.file.StandardOpenOption.CREATE, java.nio.file.StandardOpenOption.APPEND);
        } catch (Exception failure) {
            report(output, failure);
        }
    }

    private static void report(Path output, Throwable failure) {
        var trace = new StringWriter();
        failure.printStackTrace(new PrintWriter(trace));
        try {
            Files.writeString(output.resolve("gui-failure.txt"), trace.toString());
        } catch (Exception writeFailure) {
            failure.addSuppressed(writeFailure);
            failure.printStackTrace();
        }
    }
}
