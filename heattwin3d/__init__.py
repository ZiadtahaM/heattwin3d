"""HeatTwin3D - Planning law in 3D.

Turns XPlanGML development plans (Bebauungspläne, XPlanung 5.x) into
auditable OGC 3D Tiles 1.1 "regulatory envelopes" with per-feature
provenance metadata (EXT_mesh_features + EXT_structural_metadata).
"""

__version__ = "0.3.0"

#: Default storey height in metres used to convert "Z" (number of full
#: storeys, Vollgeschosse) into a height and existing heights into storeys.
DEFAULT_STOREY_HEIGHT_M = 3.0

#: Legal reference attached to every zone record.
LEGAL_REF = "BauGB §9 Abs.1 Nr.1; BauNVO §16-§20"
