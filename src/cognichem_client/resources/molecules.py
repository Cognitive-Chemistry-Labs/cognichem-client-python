"""Structure drawing and property resource clients (``/depict``, ``/describe``).

Structures are drawn and described on CogniChem servers and never sent to
another service. These calls are free and need only ``read`` scope.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from cognichem_client._http import AsyncHttpClient, HttpClient
from cognichem_client.constants import ROUTES
from cognichem_client.types import (
    DepictionList,
    DescriptionList,
    ExplanationDepiction,
)

Theme = Literal["light", "dark"]
StructureFormat = Literal["smiles", "molblock", "mol2block", "pdbblock"]


def _items(values: Sequence[str]) -> list[str]:
    """Treat a bare string as one item.

    Parameters
    ----------
    values : sequence of str
        Inputs.

    Returns
    -------
    list of str
        Inputs as a list.
    """
    return [values] if isinstance(values, str) else list(values)


class MoleculesResource:
    """Synchronous structure drawings and properties.

    Parameters
    ----------
    http : HttpClient
        Shared HTTP transport.
    """

    def __init__(self, http: HttpClient) -> None:
        """Attach the shared HTTP transport.

        Parameters
        ----------
        http : HttpClient
            Shared HTTP transport.
        """
        self._http = http

    def depict(
        self,
        smiles: Sequence[str],
        *,
        width: int | None = None,
        height: int | None = None,
        theme: Theme | None = None,
    ) -> DepictionList:
        """Draw 2D structures from SMILES as SVG.

        Parameters
        ----------
        smiles : sequence of str
            Up to 20 SMILES (1-1000 characters each).
        width, height : int or None, optional
            Size in pixels (server defaults 300 x 220).
        theme : {"light", "dark"} or None, optional
            The page the drawing goes on (server default ``light``).

        Returns
        -------
        DepictionList
            One drawing per SMILES, in order; a SMILES that cannot be drawn
            has ``svg=None`` and an ``error`` code.
        """
        body: dict[str, Any] = {"smiles": _items(smiles)}
        body.update(
            {
                k: v
                for k, v in {"width": width, "height": height, "theme": theme}.items()
                if v is not None
            }
        )
        data = self._http.request("POST", ROUTES["depict"], json=body)
        return DepictionList.model_validate(data)

    def depict_reactions(
        self,
        reactions: Sequence[str],
        *,
        width: int | None = None,
        height: int | None = None,
        theme: Theme | None = None,
    ) -> DepictionList:
        """Draw reactions from reaction SMILES as SVG.

        Atom maps are drawn when present.

        Parameters
        ----------
        reactions : sequence of str
            Up to 20 reaction SMILES (3-2000 characters each); CXSMILES
            extensions are refused.
        width, height : int or None, optional
            Size in pixels (server defaults 600 x 220).
        theme : {"light", "dark"} or None, optional
            The page the drawing goes on (server default ``light``).

        Returns
        -------
        DepictionList
            One drawing per reaction, in order.
        """
        body: dict[str, Any] = {"reactions": _items(reactions)}
        body.update(
            {
                k: v
                for k, v in {"width": width, "height": height, "theme": theme}.items()
                if v is not None
            }
        )
        data = self._http.request("POST", ROUTES["depict_reactions"], json=body)
        return DepictionList.model_validate(data)

    def depict_explanation(
        self,
        input_data: str,
        atom_values: Sequence[float],
        *,
        input_format: StructureFormat = "smiles",
        annotate_values: bool = False,
        scale_minimum: float | None = None,
        scale_maximum: float | None = None,
        width: int | None = None,
        height: int | None = None,
        theme: Theme | None = None,
    ) -> ExplanationDepiction:
        """Draw a structure with its atoms coloured by a signed value each.

        For example the ``atom_contributions`` of an MPNN or QSAR prediction:
        orange where a value is positive, blue where it is negative.

        Parameters
        ----------
        input_data : str
            The structure: a SMILES, or a MOL, MOL2, or PDB block.
        atom_values : sequence of float
            One value per atom, in the order the structure is read.
        input_format : {"smiles", "molblock", "mol2block", "pdbblock"}, optional
            Format of ``input_data``.
        annotate_values : bool, optional
            Write each atom's value next to it.
        scale_minimum, scale_maximum : float or None, optional
            Most negative / most positive value drawn elsewhere on the same
            scale (e.g. a 3D view beside this drawing).
        width, height : int or None, optional
            Size in pixels (server defaults 520 x 380).
        theme : {"light", "dark"} or None, optional
            The page the drawing goes on (server default ``light``).

        Returns
        -------
        ExplanationDepiction
            SVG plus the scale (``minimum``, ``maximum``, ``limit``) and
            ``palette`` for a legend.
        """
        body: dict[str, Any] = {
            "input_data": input_data,
            "input_format": input_format,
            "atom_values": list(atom_values),
            "annotate_values": annotate_values,
        }
        options = {
            "scale_minimum": scale_minimum,
            "scale_maximum": scale_maximum,
            "width": width,
            "height": height,
            "theme": theme,
        }
        body.update({k: v for k, v in options.items() if v is not None})
        data = self._http.request("POST", ROUTES["depict_explanations"], json=body)
        return ExplanationDepiction.model_validate(data)

    def describe(self, smiles: Sequence[str]) -> DescriptionList:
        """Compute molecular properties from SMILES.

        Formula, masses, cLogP, TPSA, H-bond counts, rings, charge, QED,
        Lipinski and Veber checks, PAINS / Brenk alerts, stereo counts,
        InChI / InChIKey, and mass-spec hints.

        Parameters
        ----------
        smiles : sequence of str
            Up to 20 SMILES (1-1000 characters each).

        Returns
        -------
        DescriptionList
            One entry per SMILES, in order; a SMILES that cannot be described
            has ``properties=None`` and an ``error`` code.
        """
        data = self._http.request(
            "POST", ROUTES["describe"], json={"smiles": _items(smiles)}
        )
        return DescriptionList.model_validate(data)


class AsyncMoleculesResource:
    """Asynchronous structure drawings and properties.

    Parameters
    ----------
    http : AsyncHttpClient
        Shared async HTTP transport.
    """

    def __init__(self, http: AsyncHttpClient) -> None:
        """Attach the shared HTTP transport.

        Parameters
        ----------
        http : AsyncHttpClient
            Shared async HTTP transport.
        """
        self._http = http

    async def depict(
        self,
        smiles: Sequence[str],
        *,
        width: int | None = None,
        height: int | None = None,
        theme: Theme | None = None,
    ) -> DepictionList:
        """Draw 2D structures from SMILES as SVG.

        Parameters
        ----------
        smiles : sequence of str
            Up to 20 SMILES (1-1000 characters each).
        width, height : int or None, optional
            Size in pixels (server defaults 300 x 220).
        theme : {"light", "dark"} or None, optional
            The page the drawing goes on (server default ``light``).

        Returns
        -------
        DepictionList
            One drawing per SMILES, in order; a SMILES that cannot be drawn
            has ``svg=None`` and an ``error`` code.
        """
        body: dict[str, Any] = {"smiles": _items(smiles)}
        body.update(
            {
                k: v
                for k, v in {"width": width, "height": height, "theme": theme}.items()
                if v is not None
            }
        )
        data = await self._http.request("POST", ROUTES["depict"], json=body)
        return DepictionList.model_validate(data)

    async def depict_reactions(
        self,
        reactions: Sequence[str],
        *,
        width: int | None = None,
        height: int | None = None,
        theme: Theme | None = None,
    ) -> DepictionList:
        """Draw reactions from reaction SMILES as SVG.

        Atom maps are drawn when present.

        Parameters
        ----------
        reactions : sequence of str
            Up to 20 reaction SMILES (3-2000 characters each); CXSMILES
            extensions are refused.
        width, height : int or None, optional
            Size in pixels (server defaults 600 x 220).
        theme : {"light", "dark"} or None, optional
            The page the drawing goes on (server default ``light``).

        Returns
        -------
        DepictionList
            One drawing per reaction, in order.
        """
        body: dict[str, Any] = {"reactions": _items(reactions)}
        body.update(
            {
                k: v
                for k, v in {"width": width, "height": height, "theme": theme}.items()
                if v is not None
            }
        )
        data = await self._http.request("POST", ROUTES["depict_reactions"], json=body)
        return DepictionList.model_validate(data)

    async def depict_explanation(
        self,
        input_data: str,
        atom_values: Sequence[float],
        *,
        input_format: StructureFormat = "smiles",
        annotate_values: bool = False,
        scale_minimum: float | None = None,
        scale_maximum: float | None = None,
        width: int | None = None,
        height: int | None = None,
        theme: Theme | None = None,
    ) -> ExplanationDepiction:
        """Draw a structure with its atoms coloured by a signed value each.

        For example the ``atom_contributions`` of an MPNN or QSAR prediction:
        orange where a value is positive, blue where it is negative.

        Parameters
        ----------
        input_data : str
            The structure: a SMILES, or a MOL, MOL2, or PDB block.
        atom_values : sequence of float
            One value per atom, in the order the structure is read.
        input_format : {"smiles", "molblock", "mol2block", "pdbblock"}, optional
            Format of ``input_data``.
        annotate_values : bool, optional
            Write each atom's value next to it.
        scale_minimum, scale_maximum : float or None, optional
            Most negative / most positive value drawn elsewhere on the same
            scale (e.g. a 3D view beside this drawing).
        width, height : int or None, optional
            Size in pixels (server defaults 520 x 380).
        theme : {"light", "dark"} or None, optional
            The page the drawing goes on (server default ``light``).

        Returns
        -------
        ExplanationDepiction
            SVG plus the scale (``minimum``, ``maximum``, ``limit``) and
            ``palette`` for a legend.
        """
        body: dict[str, Any] = {
            "input_data": input_data,
            "input_format": input_format,
            "atom_values": list(atom_values),
            "annotate_values": annotate_values,
        }
        options = {
            "scale_minimum": scale_minimum,
            "scale_maximum": scale_maximum,
            "width": width,
            "height": height,
            "theme": theme,
        }
        body.update({k: v for k, v in options.items() if v is not None})
        data = await self._http.request(
            "POST", ROUTES["depict_explanations"], json=body
        )
        return ExplanationDepiction.model_validate(data)

    async def describe(self, smiles: Sequence[str]) -> DescriptionList:
        """Compute molecular properties from SMILES.

        Formula, masses, cLogP, TPSA, H-bond counts, rings, charge, QED,
        Lipinski and Veber checks, PAINS / Brenk alerts, stereo counts,
        InChI / InChIKey, and mass-spec hints.

        Parameters
        ----------
        smiles : sequence of str
            Up to 20 SMILES (1-1000 characters each).

        Returns
        -------
        DescriptionList
            One entry per SMILES, in order; a SMILES that cannot be described
            has ``properties=None`` and an ``error`` code.
        """
        data = await self._http.request(
            "POST", ROUTES["describe"], json={"smiles": _items(smiles)}
        )
        return DescriptionList.model_validate(data)
