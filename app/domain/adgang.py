"""Adgang pr. modul: hvilke dele af IN-BASE en bruger må se.

Administratorer har altid adgang til alt. For andre brugere gemmes en liste
af moduler på profilen ("moduler"); None betyder standarden (ingen moduler –
Telefoner skal gives udtrykkeligt). Indstillinger kan alle altid se.

Låsen gælder i programmet (menu, sider og hvilke data der hentes). Telefoner
er også låst i databasen (inbase_has_module, migrering 010).

Nye moduler tilføjes i MODULER og i check-betingelsen på
user_profiles.module_access (migrering 010, udvidet i 020).
"""
from typing import Optional

TELEFONER = "telefoner"

# Modul -> navn (som i menuen).
MODULER = {
    TELEFONER: "Telefoner (MDM)",
}
STANDARD = ()


def modul_for_side(noegle: str) -> Optional[str]:
    """Menupunktets nøgle ("telefoner", "telefoner_arkiv" …) -> modul, eller None (altid åben)."""
    if noegle.startswith("telefoner_"):
        return TELEFONER
    return noegle if noegle in MODULER else None


def moduler_for(bruger: Optional[dict]) -> tuple:
    """De moduler, brugeren har adgang til."""
    if not bruger:
        return ()
    if bruger.get("rolle") == "Administrator":
        return tuple(MODULER)
    valgte = bruger.get("moduler")
    return STANDARD if valgte is None else tuple(m for m in MODULER if m in valgte)


def har_adgang(bruger: Optional[dict], modul: Optional[str]) -> bool:
    return modul is None or modul in moduler_for(bruger)


def normaliser(moduler) -> list[str]:
    """Kendte moduler i fast rækkefølge (ukendte ignoreres)."""
    return [m for m in MODULER if m in set(moduler or ())]
