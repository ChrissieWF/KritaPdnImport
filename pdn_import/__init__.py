from krita import Krita

from .pdn_import import PdnImportExtension

Krita.instance().addExtension(PdnImportExtension(Krita.instance()))
