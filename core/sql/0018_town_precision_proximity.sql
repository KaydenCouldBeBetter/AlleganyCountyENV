-- D67: a site whose source names only its town (location_precision = 'town', e.g. DEC spills) is stored at a
-- stand-in point inside that town. Distances from that point mean nothing, so the proximity functions of 0011
-- treat such sites by what is known: in a town, at an unknown spot.
--   pressures_near (from a site):          left out; the distance is unknown.
--   pressures_near_town (from a boundary): kept for its own town only, at 0 m (it is inside the town);
--                                          left out for other towns, where the distance is unknown.
-- Same signatures, so CREATE OR REPLACE keeps the grants made in 0011.

CREATE OR REPLACE FUNCTION analysis.pressures_near(p_site_id bigint, p_radius_km numeric, p_site_types text[] DEFAULT NULL)
RETURNS TABLE (site_id bigint, site_type_code text, locality_id bigint, distance_m double precision)
LANGUAGE plpgsql STABLE AS $$
BEGIN
    PERFORM analysis.check_radius(p_radius_km);
    RETURN QUERY
    SELECT p.id, p.site_type_id::text, p.locality_id,
           ST_Distance(p.location::geography, m.location::geography)
    FROM public.core_site m
    JOIN public.core_site p
      ON p.id <> m.id
     AND p.location_precision = 'exact'
     AND ST_DWithin(p.location::geography, m.location::geography, p_radius_km * 1000)
    JOIN public.core_sitetype t ON t.code = p.site_type_id AND t.kind = 'pressure'
    WHERE m.id = p_site_id
      AND (p_site_types IS NULL OR p.site_type_id = ANY (p_site_types))
    ORDER BY 4, 1;
END $$;

CREATE OR REPLACE FUNCTION analysis.pressures_near_town(p_locality_id bigint, p_radius_km numeric, p_site_types text[] DEFAULT NULL)
RETURNS TABLE (site_id bigint, site_type_code text, locality_id bigint, distance_m double precision)
LANGUAGE plpgsql STABLE AS $$
BEGIN
    PERFORM analysis.check_radius(p_radius_km);
    RETURN QUERY
    SELECT p.id, p.site_type_id::text, p.locality_id,
           CASE WHEN p.location_precision = 'town' THEN 0::double precision
                ELSE ST_Distance(l.boundary::geography, p.location::geography) END
    FROM public.core_locality l
    JOIN public.core_site p
      ON (p.location_precision = 'exact' AND ST_DWithin(l.boundary::geography, p.location::geography, p_radius_km * 1000))
      OR (p.location_precision = 'town' AND p.locality_id = l.id)
    JOIN public.core_sitetype t ON t.code = p.site_type_id AND t.kind = 'pressure'
    WHERE l.id = p_locality_id
      AND (p_site_types IS NULL OR p.site_type_id = ANY (p_site_types))
    ORDER BY 4, 1;
END $$;
