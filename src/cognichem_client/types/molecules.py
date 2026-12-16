"""Models for structure drawings and properties under ``/depict`` and
``/describe``."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Depiction(BaseModel):
    """One drawing, in request order.

    Attributes
    ----------
    svg : str or None
        SVG document with a transparent background; ``None`` on error.
    error : str or None
        ``unparseable``, ``too_large``, or ``render_failed``.
    """

    svg: str | None = None
    error: str | None = None


class DepictionList(BaseModel):
    """Drawings for each SMILES or reaction, in request order.

    Attributes
    ----------
    items : list of Depiction
        One drawing per input.
    """

    items: list[Depiction] = Field(default_factory=list)


class ExplanationPalette(BaseModel):
    """Colours of an explanation drawing's scale.

    Attributes
    ----------
    negative, neutral, positive : str
        Colours for the largest negative values, zero, and the largest
        positive values.
    """

    negative: str
    neutral: str
    positive: str


class ExplanationDepiction(BaseModel):
    """A structure drawn with a signed value on every atom.

    Attributes
    ----------
    svg : str or None
        SVG document; ``None`` on error.
    error : str or None
        ``unparseable``, ``too_large``, ``render_failed``, or
        ``atom_count_mismatch``.
    palette : ExplanationPalette
        Scale colours, for a legend.
    minimum, maximum : float or None
        Most negative / most positive value on the scale (0 when none).
    limit : float or None
        Largest absolute value on the scale, drawn at full colour.
    """

    svg: str | None = None
    error: str | None = None
    palette: ExplanationPalette
    minimum: float | None = None
    maximum: float | None = None
    limit: float | None = None


class RuleCheck(BaseModel):
    """A drug-likeness rule check.

    Attributes
    ----------
    passes : bool
        Within the rule (API field ``pass``).
    violations : list of str
        Properties over their limit.
    """

    model_config = ConfigDict(populate_by_name=True)

    passes: bool = Field(alias="pass")
    violations: list[str] = Field(default_factory=list)


class StructuralAlerts(BaseModel):
    """PAINS and Brenk substructure alerts.

    Attributes
    ----------
    pains, brenk : list of str
        Matched alert names.
    """

    pains: list[str] = Field(default_factory=list)
    brenk: list[str] = Field(default_factory=list)


class MsAdduct(BaseModel):
    """A common ESI adduct.

    Attributes
    ----------
    adduct : str
        Adduct notation, e.g. ``[M+H]+``.
    charge : int
        Ion charge.
    mz : float
        m/z, electron mass included.
    """

    adduct: str
    charge: int
    mz: float


class IsotopePeak(BaseModel):
    """One isotope peak of the molecular formula.

    Attributes
    ----------
    mass : float
        Abundance-weighted mass of the peak, Da.
    relative : float
        Intensity relative to the base peak (100).
    """

    mass: float
    relative: float


class MassSpecHints(BaseModel):
    """Adduct m/z values and isotope pattern.

    Attributes
    ----------
    adducts : list of MsAdduct
        Common ESI adducts; empty for a charged structure.
    isotopes : list of IsotopePeak
        First isotope peaks (at least 0.1%).
    """

    adducts: list[MsAdduct] = Field(default_factory=list)
    isotopes: list[IsotopePeak] = Field(default_factory=list)


class StereoCount(BaseModel):
    """Defined and undefined stereo elements of one kind.

    Attributes
    ----------
    defined, undefined : int
        Elements the structure fixes, and those it leaves open.
    """

    defined: int
    undefined: int


class StereoSummary(BaseModel):
    """Stereocentres and E/Z double bonds.

    Attributes
    ----------
    stereocenters, double_bonds : StereoCount
        Counts per kind.
    """

    stereocenters: StereoCount
    double_bonds: StereoCount


class MolecularProperties(BaseModel):
    """Properties computed from one SMILES on CogniChem servers.

    Attributes
    ----------
    formula : str
        Molecular formula (Hill order).
    mw : float
        Average molecular weight, g/mol.
    monoisotopic_mass : float
        Monoisotopic mass, Da.
    clogp : float
        Crippen cLogP.
    tpsa : float
        Topological polar surface area, Å².
    hbd, hba : int
        H-bond donors and acceptors (Lipinski).
    rotatable_bonds, aromatic_rings, heavy_atoms, formal_charge : int
        Counts and net formal charge.
    qed : float or None
        QED drug-likeness, 0-1.
    lipinski, veber : RuleCheck
        Rule-of-five and Veber checks.
    alerts : StructuralAlerts
        PAINS / Brenk alerts.
    stereo : StereoSummary
        Defined and undefined stereo elements.
    inchi, inchi_key : str or None
        Standard InChI and InChIKey.
    ms : MassSpecHints or None
        Adduct m/z values and isotope pattern.
    """

    formula: str
    mw: float
    monoisotopic_mass: float
    clogp: float
    tpsa: float
    hbd: int
    hba: int
    rotatable_bonds: int
    aromatic_rings: int
    heavy_atoms: int
    formal_charge: int
    qed: float | None = None
    lipinski: RuleCheck
    veber: RuleCheck
    alerts: StructuralAlerts
    stereo: StereoSummary
    inchi: str | None = None
    inchi_key: str | None = None
    ms: MassSpecHints | None = None


class Description(BaseModel):
    """Properties of one SMILES, in request order.

    Attributes
    ----------
    properties : MolecularProperties or None
        Computed properties; ``None`` on error.
    error : str or None
        ``unparseable``, ``too_large``, or ``describe_failed``.
    """

    properties: MolecularProperties | None = None
    error: str | None = None


class DescriptionList(BaseModel):
    """Properties for each SMILES, in request order.

    Attributes
    ----------
    items : list of Description
        One entry per SMILES.
    """

    items: list[Description] = Field(default_factory=list)
