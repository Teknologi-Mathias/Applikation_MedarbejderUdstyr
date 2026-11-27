-- IN-BASE 028: Oprydning – IN-BASE er nu en ren MDM-app (IN-BASE 2.0)
--
-- Køres én gang i Supabase Dashboard → SQL Editor EFTER 027 – og FØRST, når alle
-- pc'er kører IN-BASE 2.0.0 eller nyere (Indstillinger → Brugere → kolonnen Version).
-- IN-BASE 1.x bruger tabellerne og funktionerne nedenfor og holder op med at virke.
-- Tag en backup først (scripts/backup_supabase.ps1). Den fulde app ligger i git
-- (tag v1.0.6-fuld, gren arkiv/fuld-app).
--
-- Fjernes (aldrig i produktion): onboarding/offboarding (sager, personer, ansættelser,
-- opgaver, rykkere, tidslinjer, skabeloner, områder, stillinger), Ønsker & Udvikling,
-- Kalender og det gamle minut-tjek (inbase_tick).
--
-- RØRES IKKE: telefonerne (mdm_devices, mdm_app_release, mdm_signing_key og alle
-- inbase_mdm_*-funktioner – også telefonernes anonyme tjek), brugere og profiler
-- (user_profiles, login, moduladgang, inbase_has_module), central opdatering
-- (app_releases, inbase_client_requirements, min_klient_version i app_settings)
-- og schema_migrations.
--
-- Vagt: findes der en aktiv bruger, hvis pc har meldt en version før 2.0.0 inden for
-- de seneste 30 dage, stopper migreringen uden at ændre noget. Er det kendt og i
-- orden (fx en pc, der ikke bruges mere), kan vagten slås fra i samme kørsel med:
--   set inbase.tving_oprydning = 'JA';

do $$
declare
    v_gamle text;
begin
    if coalesce(current_setting('inbase.tving_oprydning', true), '') = 'JA' then
        return;
    end if;
    select string_agg(username || ' (' || client_version || ')', ', ' order by username)
    into v_gamle
    from public.user_profiles
    where active and client_version ~ '^\d+\.\d+\.\d+$'
      and split_part(client_version, '.', 1)::int < 2
      and client_seen_at > now() - interval '30 days';
    if v_gamle is not null then
        raise exception 'Disse pc''er kører stadig IN-BASE 1.x: %. Opdatér dem til 2.0 først.',
            v_gamle;
    end if;
end;
$$;

-- ---------- Funktioner (før tabellerne – nogle tager deres rækketyper) ----------
-- Uden cascade: afhænger noget, der skal blive, af dem, stopper migreringen.

drop function if exists public.inbase_tick();
drop function if exists public.inbase_case_signature(text);
drop function if exists public.inbase_save_case(jsonb, integer);
drop function if exists public.inbase_delete_case(uuid, integer);
drop function if exists public.inbase_save_workflow_template(jsonb);
drop function if exists public.inbase_delete_workflow_template(uuid);
drop function if exists public.inbase_write_row(regclass, jsonb, uuid);
drop function if exists public.inbase_insert_rows(regclass, jsonb);
drop function if exists public.inbase_columns(regclass, jsonb);

drop function if exists public.inbase_create_request(jsonb);
drop function if exists public.inbase_update_request(uuid, integer, jsonb);
drop function if exists public.inbase_add_request_comment(uuid, text, boolean);
drop function if exists public.inbase_validate_request(public.development_requests);
drop function if exists public.inbase_request_transition_allowed(text, text);

drop function if exists public.inbase_calendars();
drop function if exists public.inbase_calendar_signature();
drop function if exists public.inbase_calendar_create(jsonb);
drop function if exists public.inbase_calendar_update(uuid, integer, jsonb);
drop function if exists public.inbase_calendar_delete(uuid);
drop function if exists public.inbase_calendar_events(timestamptz, timestamptz);
drop function if exists public.inbase_calendar_event_create(jsonb);
drop function if exists public.inbase_calendar_event_update(uuid, integer, jsonb);
drop function if exists public.inbase_calendar_event_delete(uuid);
drop function if exists public.inbase_calendar_import(uuid, jsonb);
drop function if exists public.inbase_calendar_require(uuid, text[]);
drop function if exists public.inbase_calendar_require_event(public.calendar_events, boolean);
drop function if exists public.inbase_calendar_event_fields(public.calendar_events, jsonb);
drop function if exists public.inbase_calendar_event_json(public.calendar_events);
drop function if exists public.inbase_calendar_event_view(public.calendar_events, text);
drop function if exists public.inbase_calendar_json(public.calendars);
drop function if exists public.inbase_calendar_can_moderate(uuid);
drop function if exists public.inbase_calendar_access(uuid);

-- ---------- Tabeller (i én sætning, så fremmednøglerne imellem dem er ligegyldige) ----
-- Politikker, triggere og indeks på tabellerne forsvinder med dem.

drop table if exists
    public.audit_events, public.case_reminders, public.case_tasks, public.lifecycle_cases,
    public.employment_records, public.people,
    public.workflow_template_tasks, public.workflow_template_versions, public.workflow_templates,
    public.message_templates, public.notification_rules,
    public.development_request_comments, public.development_request_events,
    public.development_requests,
    public.calendar_shares, public.calendar_events, public.calendars,
    public.areas, public.positions;

-- ---------- Indstillinger, som kun onboarding/offboarding brugte ----------------
-- min_klient_version (central opdatering) bliver.

delete from public.app_settings
where key in ('udstyrsprofiler', 'opbevaring_maaneder', 'backup_antal', 'backup_mappe',
              'ansvarlige', 'naermer_sig_dage', 'stillestaaende_dage');

-- ---------- Moduladgang: standarden (module_access = null) er nu ingen moduler ----
-- Før gav null adgang til onboarding, offboarding, ønsker og kalender – der findes ikke
-- mere. Telefoner skal stadig gives udtrykkeligt (Indstillinger → Brugere → Moduladgang).

create or replace function public.inbase_has_module(p_module text)
returns boolean language sql stable security definer set search_path = '' as $$
    select exists (
        select 1 from public.user_profiles
        where id = auth.uid() and active and (
            role = 'Administrator'
            or p_module = any(module_access)));
$$;

insert into public.schema_migrations (version, name) values (28, '028_mdm_oprydning')
on conflict (version) do nothing;
