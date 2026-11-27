"""Brugerens præferencer (tema, Windows-notifikationer) i Supabase."""
from app.repositories.supabase import mapping
from app.repositories.supabase.klient import kald


class SupabasePraeferenceRepository:
    """Tema og Windows-notifikationer på brugerens egen profil (user_profiles)."""

    def __init__(self, klient):
        self.klient = klient

    def hent(self, brugernavn: str) -> dict:
        if not brugernavn:
            return {}
        with kald("hente dine præferencer"):
            svar = (self.klient.table("user_profiles").select("theme, windows_notifications")
                    .eq("username", brugernavn).limit(1).execute())
        return mapping.praeference_fra_raekke(svar.data[0]) if svar.data else {}

    def gem(self, brugernavn: str, praeferencer: dict) -> None:
        with kald("gemme dine præferencer"):
            self.klient.table("user_profiles").update(
                mapping.praeference_til_raekke(praeferencer)).eq("username", brugernavn).execute()
