-- IN-BASE 030: Pilotudgivelse af styrings-appen til udvalgte telefoner
--
-- Køres én gang i Supabase Dashboard → SQL Editor EFTER 029.
-- Telefonerne skal ikke opdateres: styrings-app 8.0+ henter allerede den version, tjekket
-- tilbyder (migrering 026) – her får udvalgte telefoner blot en anden version tilbudt.
--
-- Telefoner → Opdater telefoner → "Udgiv til udvalgte telefoner…": IN-BASE lægger den nye
-- styrings-app her sammen med de valgte telefoner. En telefon på listen får pilotversionen
-- ved sit tjek, så længe den er nyere end den, der er udgivet til alle. Alle andre får den
-- almindelige udgivelse som før. Når en version udgives til alle telefoner, fjernes en pilot
-- med samme eller ældre version af sig selv. "Stop pilot" fjerner den med det samme
-- (telefoner, der allerede har installeret den, beholder den – Android nedgraderer ikke).
--
--   mdm_app_pilot  én række: pilotversionen og de telefoner (id'er), der får den
--
-- Trafik: ca. 2 MB pr. pilottelefon pr. pilotudgivelse.

create table if not exists public.mdm_app_pilot (
    id                    integer primary key default 1 check (id = 1),
    version_code          integer not null check (version_code > 0),
    version_name          text not null check (length(version_name) between 1 and 20),
    sha256                text not null,
    size_bytes            integer not null,
    apk                   bytea not null,
    device_ids            uuid[] not null check (cardinality(device_ids) between 1 and 200),
    published_at          timestamptz not null default now(),
    published_by_username text not null default ''
);
revoke all on public.mdm_app_pilot from anon, authenticated, public;
grant all on public.mdm_app_pilot to service_role;
alter table public.mdm_app_pilot enable row level security;

-- Gælder piloten for telefonen? (på listen og nyere end den almindelige udgivelse)
create or replace function public.inbase_mdm_pilot_gaelder(p_device_id uuid)
returns boolean language sql stable security definer set search_path = '' as $$
    select exists (
        select 1 from public.mdm_app_pilot p
        where p.id = 1 and p_device_id = any(p.device_ids)
          and p.version_code > coalesce(
              (select r.version_code from public.mdm_app_release r where r.id = 1), 0));
$$;
revoke execute on function public.inbase_mdm_pilot_gaelder(uuid) from public, anon, authenticated;

-- ---------- Pilot (IN-BASE) --------------------------------------------------
-- Piloten uden selve filen ({} = ingen pilot).
create or replace function public.inbase_mdm_pilot_info()
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
    if not public.inbase_has_module('telefoner') then
        raise exception 'Du har ikke adgang til Telefoner.' using errcode = 'IB403';
    end if;
    return coalesce((select jsonb_build_object(
                        'version_code', version_code, 'version_name', version_name,
                        'sha256', sha256, 'size_bytes', size_bytes,
                        'published_at', published_at, 'published_by', published_by_username,
                        'devices', to_jsonb(device_ids))
                     from public.mdm_app_pilot where id = 1), '{}'::jsonb);
end;
$$;
revoke execute on function public.inbase_mdm_pilot_info() from public, anon;
grant execute on function public.inbase_mdm_pilot_info() to authenticated;

-- Udgiv til udvalgte telefoner (erstatter en tidligere pilot).
create or replace function public.inbase_mdm_publish_pilot(p_version_code integer,
                                                            p_version_name text, p_apk text,
                                                            p_device_ids uuid[])
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
    v_apk   bytea;
    v_nu    integer;
    v_ids   uuid[];
begin
    if not public.inbase_has_module('telefoner') then
        raise exception 'Du har ikke adgang til Telefoner.' using errcode = 'IB403';
    end if;
    v_apk := decode(coalesce(p_apk, ''), 'base64');
    if length(v_apk) < 4 or substring(v_apk from 1 for 4) <> '\x504b0304'::bytea then
        raise exception 'Filen er ikke en Android-app (APK).' using errcode = 'IB422';
    end if;
    if length(v_apk) > 30 * 1024 * 1024 then
        raise exception 'Styrings-appen er for stor (højst 30 MB).' using errcode = 'IB422';
    end if;
    select version_code into v_nu from public.mdm_app_release where id = 1;
    if v_nu is not null and p_version_code <= v_nu then
        raise exception 'Version % er allerede udgivet til alle. Byg en nyere version (højere versionCode).',
            v_nu using errcode = 'IB422';
    end if;
    select array_agg(distinct d.id) into v_ids from public.mdm_devices d
    where d.id = any(coalesce(p_device_ids, '{}')) and d.archived_at is null;
    if v_ids is null then
        raise exception 'Vælg mindst én telefon.' using errcode = 'IB422';
    end if;
    if cardinality(v_ids) <> (select count(distinct x) from unnest(p_device_ids) x) then
        raise exception 'En af de valgte telefoner findes ikke (eller er arkiveret).'
            using errcode = 'IB422';
    end if;
    insert into public.mdm_app_pilot (id, version_code, version_name, sha256, size_bytes, apk,
                                      device_ids, published_at, published_by_username)
    values (1, p_version_code, trim(p_version_name), encode(sha256(v_apk), 'hex'), length(v_apk),
            v_apk, v_ids, now(), public.inbase_current_username())
    on conflict (id) do update set
        version_code = excluded.version_code, version_name = excluded.version_name,
        sha256 = excluded.sha256, size_bytes = excluded.size_bytes, apk = excluded.apk,
        device_ids = excluded.device_ids, published_at = excluded.published_at,
        published_by_username = excluded.published_by_username;
    return public.inbase_mdm_pilot_info();
end;
$$;
revoke execute on function public.inbase_mdm_publish_pilot(integer, text, text, uuid[])
    from public, anon;
grant execute on function public.inbase_mdm_publish_pilot(integer, text, text, uuid[])
    to authenticated;

create or replace function public.inbase_mdm_stop_pilot()
returns void language plpgsql security definer set search_path = '' as $$
begin
    if not public.inbase_has_module('telefoner') then
        raise exception 'Du har ikke adgang til Telefoner.' using errcode = 'IB403';
    end if;
    delete from public.mdm_app_pilot where id = 1;
end;
$$;
revoke execute on function public.inbase_mdm_stop_pilot() from public, anon;
grant execute on function public.inbase_mdm_stop_pilot() to authenticated;

-- ---------- Udgiv til alle (som 026 + fjern en overhalet pilot) -------------
create or replace function public.inbase_mdm_publish_app(p_version_code integer,
                                                          p_version_name text, p_apk text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
    v_apk bytea;
    v_nu  integer;
begin
    if not public.inbase_has_module('telefoner') then
        raise exception 'Du har ikke adgang til Telefoner.' using errcode = 'IB403';
    end if;
    v_apk := decode(coalesce(p_apk, ''), 'base64');
    if length(v_apk) < 4 or substring(v_apk from 1 for 4) <> '\x504b0304'::bytea then
        raise exception 'Filen er ikke en Android-app (APK).' using errcode = 'IB422';
    end if;
    if length(v_apk) > 30 * 1024 * 1024 then
        raise exception 'Styrings-appen er for stor (højst 30 MB).' using errcode = 'IB422';
    end if;
    select version_code into v_nu from public.mdm_app_release where id = 1;
    if v_nu is not null and p_version_code <= v_nu then
        raise exception 'Version % er allerede udgivet. Byg en nyere version (højere versionCode).',
            v_nu using errcode = 'IB422';
    end if;
    insert into public.mdm_app_release (id, version_code, version_name, sha256, size_bytes, apk,
                                        published_at, published_by_username)
    values (1, p_version_code, trim(p_version_name), encode(sha256(v_apk), 'hex'), length(v_apk),
            v_apk, now(), public.inbase_current_username())
    on conflict (id) do update set
        version_code = excluded.version_code, version_name = excluded.version_name,
        sha256 = excluded.sha256, size_bytes = excluded.size_bytes, apk = excluded.apk,
        published_at = excluded.published_at,
        published_by_username = excluded.published_by_username;
    delete from public.mdm_app_pilot where version_code <= p_version_code;
    return public.inbase_mdm_app_info();
end;
$$;

-- ---------- Telefonen henter appen (piloten, hvis den gælder) ---------------
create or replace function public.inbase_mdm_phone_app(p_name text, p_key text)
returns text language plpgsql stable security definer set search_path = '' as $$
declare
    v_id uuid;
begin
    v_id := (public.inbase_mdm_phone_device(p_name, p_key)).id;
    if v_id is null then
        return null;
    end if;
    -- encode() ombryder hver 76. tegn – uden linjeskift er den lettere at afkode på telefonen.
    if public.inbase_mdm_pilot_gaelder(v_id) then
        return (select replace(encode(apk, 'base64'), E'\n', '') from public.mdm_app_pilot
                where id = 1);
    end if;
    return (select replace(encode(apk, 'base64'), E'\n', '') from public.mdm_app_release
            where id = 1);
end;
$$;

-- ---------- Telefonens tjek (som 029 + pilot) --------------------------------
create or replace function public.inbase_mdm_phone_checkin(p_name text, p_key text,
                                                            p_location jsonb default null,
                                                            p_report jsonb default null)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
    v_d      public.mdm_devices%rowtype;
    v_l      jsonb := p_location;
    v_r      jsonb := coalesce(p_report, '{}'::jsonb);
    v_svar   jsonb;
    v_app    jsonb;
    v_pakker jsonb;
    v_pakke  jsonb;
begin
    v_d := public.inbase_mdm_phone_device(p_name, p_key);
    if v_d.id is null then
        return jsonb_build_object('find', false, 'laas_op', false);
    end if;
    if jsonb_typeof(v_r->'laas_op_klar') = 'boolean'
       and (v_r->>'laas_op_klar')::boolean <> v_d.unlock_ready then
        update public.mdm_devices set unlock_ready = (v_r->>'laas_op_klar')::boolean
        where id = v_d.id;
    end if;
    if jsonb_typeof(v_r->'version') = 'string' and left(v_r->>'version', 20) <> v_d.app_version then
        update public.mdm_devices set app_version = left(v_r->>'version', 20) where id = v_d.id;
    end if;
    -- Installerede versioner: kun heltal pr. rimeligt pakkenavn (højst 20), kun ved ændring.
    if jsonb_typeof(v_r->'pakker') = 'object' then
        select coalesce(jsonb_object_agg(k, v), '{}'::jsonb) into v_pakker
        from (select k, v from jsonb_each(v_r->'pakker') as e(k, v)
              where jsonb_typeof(v) = 'number' and length(k) <= 100 limit 20) x;
        if v_pakker <> v_d.packages then
            update public.mdm_devices set packages = v_pakker where id = v_d.id;
        end if;
    end if;
    -- Svar på en installation: gem det og nulstil anmodningen (kun for den anmodede app).
    if jsonb_typeof(v_r->'pakke_svar') = 'object'
       and v_r->'pakke_svar'->>'pakke' is not distinct from v_d.package_requested then
        update public.mdm_devices set
            package_result = jsonb_strip_nulls(jsonb_build_object(
                'pakke', left(v_r->'pakke_svar'->>'pakke', 100),
                'ok', coalesce((v_r->'pakke_svar'->>'ok')::boolean, false),
                'fejl', left(v_r->'pakke_svar'->>'fejl', 200),
                'version', left(v_r->'pakke_svar'->>'version', 40),
                'modtaget', now())),
            package_requested = null, package_requested_at = null, last_checkin_at = now()
        where id = v_d.id;
        v_d.package_requested := null;
    end if;
    if jsonb_typeof(v_r->'laas_op') = 'object' then
        update public.mdm_devices set
            unlock_result = jsonb_strip_nulls(jsonb_build_object(
                'ok', coalesce((v_r->'laas_op'->>'ok')::boolean, false),
                'fejl', left(v_r->'laas_op'->>'fejl', 200),
                'modtaget', now())),
            unlock_requested_at = null, last_checkin_at = now()
        where id = v_d.id;
        v_d.unlock_requested_at := null;
    end if;
    if jsonb_typeof(v_l) = 'object' then
        -- Kun de kendte felter gemmes, og teksterne afkortes.
        v_svar := jsonb_strip_nulls(jsonb_build_object(
            'lat', (v_l->>'lat')::double precision,
            'lng', (v_l->>'lng')::double precision,
            'noejagtighed', round((v_l->>'noejagtighed')::numeric),
            'batteri', round((v_l->>'batteri')::numeric),
            'tid', left(v_l->>'tid', 40),
            'fejl', left(v_l->>'fejl', 200),
            'modtaget', now()));
        update public.mdm_devices set location = v_svar, locate_requested_at = null,
                                      last_checkin_at = now()
        where id = v_d.id;
        v_d.locate_requested_at := null;
    elsif v_d.last_checkin_at is null or v_d.last_checkin_at < now() - interval '10 minutes' then
        update public.mdm_devices set last_checkin_at = now() where id = v_d.id;
    end if;
    if public.inbase_mdm_pilot_gaelder(v_d.id) then
        select jsonb_build_object('version_code', version_code, 'sha256', sha256) into v_app
        from public.mdm_app_pilot where id = 1;
    else
        select jsonb_build_object('version_code', version_code, 'sha256', sha256) into v_app
        from public.mdm_app_release where id = 1;
    end if;
    if v_d.package_requested is not null then
        select jsonb_build_object('pakke', package_name, 'version_code', version_code,
                                  'version', version_name, 'sha256', sha256)
        into v_pakke from public.mdm_app_packages where package_name = v_d.package_requested;
    end if;
    return jsonb_strip_nulls(jsonb_build_object(
        'find', v_d.locate_requested_at is not null,
        'laas_op', v_d.unlock_requested_at is not null,
        'app', v_app,
        'pakke', v_pakke));
end;
$$;

insert into public.schema_migrations (version, name) values (30, '030_mdm_app_pilot')
on conflict (version) do nothing;
