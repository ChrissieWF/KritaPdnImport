import os

from krita import Extension, InfoObject, Krita
from PyQt5.QtWidgets import QFileDialog, QMessageBox

from .pdn_reader import PdnError, read_pdn

PROFILE = "sRGB-elle-V2-srgbtrc.icc"

# Paint.NET blend mode -> Krita composite op id
BLEND_MAP = {
    "Normal": "normal",
    "Multiply": "multiply",
    "Additive": "add",
    "ColorBurn": "burn",
    "ColorDodge": "dodge",
    "Reflect": "reflect",
    "Glow": "glow",
    "Overlay": "overlay",
    "Difference": "diff",
    "Negation": "negation",
    "Lighten": "lighten",
    "Darken": "darken",
    "Screen": "screen",
    "Xor": "xor",
}


def build_document(image, name):
    app = Krita.instance()
    doc = app.createDocument(image.width, image.height, name, "RGBA", "U8", PROFILE, 72.0)
    if doc is None:
        doc = app.createDocument(image.width, image.height, name, "RGBA", "U8", "", 72.0)
    if doc is None:
        raise PdnError("Krita could not create a %dx%d document" % (image.width, image.height))

    root = doc.rootNode()
    for default_layer in list(root.childNodes()):
        default_layer.remove()

    previous = None
    for layer in image.layers:
        node = doc.createNode(layer.name, "paintlayer")
        node.setPixelData(layer.bgra, 0, 0, layer.width, layer.height)  # BGRA == Krita U8 order
        node.setOpacity(layer.opacity)
        node.setBlendingMode(BLEND_MAP.get(layer.blend_mode, "normal"))
        root.addChildNode(node, previous)
        node.setVisible(layer.visible)
        previous = node

    doc.refreshProjection()
    return doc


def open_pdn(path):
    image = read_pdn(path)
    name = os.path.splitext(os.path.basename(path))[0]
    doc = build_document(image, name)
    window = Krita.instance().activeWindow()
    if window is not None:
        window.addView(doc)
    return doc


class PdnImportExtension(Extension):
    def __init__(self, parent):
        super().__init__(parent)

    def setup(self):
        pass

    def createActions(self, window):
        action = window.createAction("import_pdn", "Import Paint.NET (.pdn)...", "tools/scripts")
        action.triggered.connect(self.import_files)

    def import_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            None, "Import Paint.NET files", "", "Paint.NET images (*.pdn)")
        failures = []
        for path in paths:
            try:
                open_pdn(path)
            except Exception as exc:
                failures.append("%s: %s" % (os.path.basename(path), exc))
        if failures:
            QMessageBox.warning(None, "PDN import", "\n".join(failures))
