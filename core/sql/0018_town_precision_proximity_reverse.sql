-- Restores the 0011 definitions (distances from every site's point, whatever its precision).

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
     AND ST_DWithin(p.location::geography, m.location::geography, p_radius_km * 1000)
    JOIN public.core_sitetype t ON t.code = p.site_type_id AND t.kind = 'pressure'
    WHERE m.id = p_site_id
      AND (p_site_types IS NULL OR p.site_type_id = ANY (p_site_types))
    ORDER BY 4, 1;
END $$;

-- Pressures within a radius of a town's boundary. Pressures inside the town are 0 m away.
CREATE OR REPLACE FUNCTION analysis.pressures_near_town(p_locality_id bigint, p_radius_km numeric, p_site_types text[] DEFAULT NULL)
RETURNS TABLE (site_id bigint, site_type_code text, locality_id bigint, distance_m double precision)
LANGUAGE plpgsql STABLE AS $$
BEGIN
    PERFORM analysis.check_radius(p_radius_km);
    RETURN QUERY
    SELECT p.id, p.site_type_id::text, p.locality_id,
           ST_Distance(l.boundary::geography, p.location::geography)
    FROM public.core_locality l
    JOIN public.core_site p ON ST_DWithin(l.boundary::geography, p.location::geography, p_radius_km * 1000)
    JOIN public.core_sitetype t ON t.code = p.site_type_id AND t.kind = 'pressure'
    WHERE l.id = p_locality_id
      AND (p_site_types IS NULL OR p.site_type_id = ANY (p_site_types))
    ORDER BY 4, 1;
END $$;
