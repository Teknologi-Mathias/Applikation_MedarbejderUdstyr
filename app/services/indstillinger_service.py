"""Indstillinger: den enkelte brugers præferencer (tema og Windows-notifikationer).

Præferencerne ligger på brugerens profil i Supabase (user_profiles), så de
følger brugeren mellem pc'er.
"""
from app.repositories.base import PraeferenceRepository
from app.repositories.fejl import ValideringsFejl

TEMAER = {"lilla": "Lilla", "lys": "Lyst (Standard)"}
STANDARD_PRAEFERENCER = {"tema": "lilla", "windows_notifikationer": True}


class IndstillingerService:
    def __init__(self, praeferencer: PraeferenceRepository):
        self.praeferencer = praeferencer

    def praeference(self, brugernavn: str) -> dict:
        return {**STANDARD_PRAEFERENCER, **self.praeferencer.hent(brugernavn)}

    def gem_praeference(self, brugernavn: str, **aendringer) -> dict:
        if "tema" in aendringer and aendringer["tema"] not in TEMAER:
            raise ValideringsFejl("Ukendt tema.")
        ny = {**self.praeference(brugernavn), **aendringer}
        self.praeferencer.gem(brugernavn, ny)
        return ny
