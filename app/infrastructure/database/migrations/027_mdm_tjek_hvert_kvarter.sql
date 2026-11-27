-- IN-BASE 027: Telefonernes tjek hvert 15. minut – "senest set" skrives hvert 10. minut
--
-- Køres én gang i Supabase Dashboard → SQL Editor EFTER 026. Kan køres med det samme:
-- telefoner og IN-BASE 1.x/2.x virker uændret (samme funktion og samme svar).
--
-- Styrings-app 8.4 tjekker ind hvert 15. minut (før: hver time). Før skrev tjekket
-- last_checkin_at højst én gang i timen, så "Senest set" i IN-BASE kunne være op til en time
-- gammel. Nu skrives det højst hvert 10. minut – stadig kun en lille opdatering af én række
-- (ca. 6 pr. telefon i timen), og svaret til telefonen er uændret.

-- ---------- Telefonens tjek (som 026, "senest set" hvert 10. minut) --------
create or replace function public.inbase_mdm_phone_checkin(p_name text, p_key text,
                                                            p_location jsonb default null,
                                                            p_report jsonb default null)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
    v_d    public.mdm_devices%rowtype;
    v_l    jsonb := p_location;
    v_r    jsonb := coalesce(p_report, '{}'::jsonb);
    v_svar jsonb;
    v_app  jsonb;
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
    return jsonb_strip_nulls(jsonb_build_object(
        'find', v_d.locate_requested_at is not null,
        'laas_op', v_d.unlock_requested_at is not null,
        'app', v_app));
end;
$$;

insert into public.schema_migrations (version, name) values (27, '027_mdm_tjek_hvert_kvarter')
on conflict (version) do nothing;
