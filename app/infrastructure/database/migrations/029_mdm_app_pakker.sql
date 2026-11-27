-- IN-BASE 029: Installér en app (fx FL-UPDATE) på én telefon ad gangen
--
-- Køres én gang i Supabase Dashboard → SQL Editor EFTER 028 (kan også køres før 028).
-- Telefoner og IN-STORE MDM 2.x virker uændret: telefonens tjek får kun en ny nøgle
-- ("pakke") i svaret til den telefon, der er bedt om at installere – styrings-app 8.4 og
-- ældre ignorerer den.
--
-- Telefoner → vælg telefonen → Handling → "Installér FL-UPDATE…": IN-STORE MDM lægger appen i
-- mdm_app_packages (kun hvis den ikke allerede ligger der i samme udgave) og sætter en
-- anmodning på den ene telefon. Telefonen (styrings-app 8.5+) ser anmodningen ved sit næste
-- tjek. Mangler appen, eller er den installerede versionCode lavere, henter den filen med sin
-- nøgle, tjekker kontrolsum og pakkenavn og installerer stille (Device Owner). En lige så ny
-- eller nyere version røres ikke. Svaret ({ok, fejl, version}) gemmes, og anmodningen nulstilles.
--
--   mdm_app_packages              én række pr. app (pakkenavn): filen, der kan installeres
--   mdm_devices.package_requested      pakkenavnet, telefonen er bedt om at installere
--   mdm_devices.package_requested_at   tidspunktet (null = ingen anmodning)
--   mdm_devices.package_result         seneste svar: {pakke, ok, fejl, version, modtaget}
--   mdm_devices.packages               telefonens installerede versioner af de apps, den har
--                                      fået anmodninger om ({pakkenavn: versionCode})
--
-- Trafik: appens størrelse ×1,33 (base64) pr. installation, plus én upload pr. ny udgave.

create table if not exists public.mdm_app_packages (
    package_name          text primary key
                          check (package_name ~ '^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$'),
    version_code          integer not null check (version_code > 0),
    version_name          text not null check (length(version_name) between 1 and 40),
    sha256                text not null,
    size_bytes            integer not null,
    apk                   bytea not null,
    published_at          timestamptz not null default now(),
    published_by_username text not null default ''
);
revoke all on public.mdm_app_packages from anon, authenticated, public;
grant all on public.mdm_app_packages to service_role;
alter table public.mdm_app_packages enable row level security;

alter table public.mdm_devices
    add column if not exists package_requested    text,
    add column if not exists package_requested_at timestamptz,
    add column if not exists package_result       jsonb,
    add column if not exists packages             jsonb not null default '{}'::jsonb;

-- ---------- Læg en app i Supabase (IN-STORE MDM) ---------------------------------
create or replace function public.inbase_mdm_publish_package(p_package text, p_version_code integer,
                                                              p_version_name text, p_apk text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
    v_apk bytea;
begin
    if not public.inbase_has_module('telefoner') then
        raise exception 'Du har ikke adgang til Telefoner.' using errcode = 'IB403';
    end if;
    if p_package = 'dk.instore.inbase.klargoering' then
        raise exception 'Styrings-appen udgives under "Udgiv til alle telefoner".'
            using errcode = 'IB422';
    end if;
    if coalesce(p_package, '') !~ '^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$' then
        raise exception 'Ugyldigt pakkenavn.' using errcode = 'IB422';
    end if;
    v_apk := decode(coalesce(p_apk, ''), 'base64');
    if length(v_apk) < 4 or substring(v_apk from 1 for 4) <> '\x504b0304'::bytea then
        raise exception 'Filen er ikke en Android-app (APK).' using errcode = 'IB422';
    end if;
    if length(v_apk) > 30 * 1024 * 1024 then
        raise exception 'Appen er for stor (højst 30 MB).' using errcode = 'IB422';
    end if;
    insert into public.mdm_app_packages (package_name, version_code, version_name, sha256,
                                         size_bytes, apk, published_at, published_by_username)
    values (p_package, p_version_code, trim(p_version_name), encode(sha256(v_apk), 'hex'),
            length(v_apk), v_apk, now(), public.inbase_current_username())
    on conflict (package_name) do update set
        version_code = excluded.version_code, version_name = excluded.version_name,
        sha256 = excluded.sha256, size_bytes = excluded.size_bytes, apk = excluded.apk,
        published_at = excluded.published_at,
        published_by_username = excluded.published_by_username;
    return public.inbase_mdm_packages_info();
end;
$$;
revoke execute on function public.inbase_mdm_publish_package(text, integer, text, text)
    from public, anon;
grant execute on function public.inbase_mdm_publish_package(text, integer, text, text)
    to authenticated;

-- Apps i Supabase uden selve filerne ([] = ingen).
create or replace function public.inbase_mdm_packages_info()
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
    if not public.inbase_has_module('telefoner') then
        raise exception 'Du har ikke adgang til Telefoner.' using errcode = 'IB403';
    end if;
    return coalesce((select jsonb_agg(jsonb_build_object(
                         'package', package_name, 'version_code', version_code,
                         'version_name', version_name, 'sha256', sha256, 'size_bytes', size_bytes,
                         'published_at', published_at, 'published_by', published_by_username)
                         order by package_name)
                     from public.mdm_app_packages), '[]'::jsonb);
end;
$$;
revoke execute on function public.inbase_mdm_packages_info() from public, anon;
grant execute on function public.inbase_mdm_packages_info() to authenticated;

-- Bed én telefon om at installere appen (p_package null = annullér anmodningen).
create or replace function public.inbase_mdm_request_package(p_device_id uuid, p_package text)
returns void language plpgsql security definer set search_path = '' as $$
begin
    if not public.inbase_has_module('telefoner') then
        raise exception 'Du har ikke adgang til Telefoner.' using errcode = 'IB403';
    end if;
    if p_package is not null
       and not exists (select 1 from public.mdm_app_packages where package_name = p_package) then
        raise exception 'Appen % ligger ikke i Supabase.', p_package using errcode = 'IB422';
    end if;
    update public.mdm_devices set
        package_requested = p_package,
        package_requested_at = case when p_package is null then null else now() end
    where id = p_device_id and archived_at is null;
    if not found then
        raise exception 'Telefonen findes ikke (eller er arkiveret).' using errcode = 'IB422';
    end if;
end;
$$;
revoke execute on function public.inbase_mdm_request_package(uuid, text) from public, anon;
grant execute on function public.inbase_mdm_request_package(uuid, text) to authenticated;

-- ---------- Telefonen henter appen (base64) – kun den, den er bedt om ----------
create or replace function public.inbase_mdm_phone_package(p_name text, p_key text, p_package text)
returns text language plpgsql stable security definer set search_path = '' as $$
declare
    v_d public.mdm_devices%rowtype;
begin
    v_d := public.inbase_mdm_phone_device(p_name, p_key);
    if v_d.id is null or v_d.package_requested is distinct from p_package then
        return null;
    end if;
    return (select replace(encode(apk, 'base64'), E'\n', '') from public.mdm_app_packages
            where package_name = p_package);
end;
$$;
revoke execute on function public.inbase_mdm_phone_package(text, text, text) from public;
grant execute on function public.inbase_mdm_phone_package(text, text, text) to anon, authenticated;

-- ---------- Telefonens tjek (som 027 + pakke) -----------------------------------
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
    select jsonb_build_object('version_code', version_code, 'sha256', sha256) into v_app
    from public.mdm_app_release where id = 1;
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

insert into public.schema_migrations (version, name) values (29, '029_mdm_app_pakker')
on conflict (version) do nothing;
