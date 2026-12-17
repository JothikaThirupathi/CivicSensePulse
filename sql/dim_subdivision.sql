-- Table: dim_subdivision | Holds VUVL subdivisions with area classification (URBAN, RURAL, MIXED, UNALLOCATED) and regulatory SoP tier.
-- Grain: One row per canonical subdivision (subdivision_key), including UNALLOCATED per BRD Rule 5.

CREATE OR REPLACE TABLE dim_subdivision AS
SELECT
    subdivision_key,
    area_type,
    sop_area_class,
    (subdivision_key <> 'UNALLOCATED') AS is_allocated
FROM (
    VALUES
        ('DHARAMPETH', 'URBAN', 'URBAN'),
        ('GANDHIBAGH', 'URBAN', 'URBAN'),
        ('MAHAL', 'URBAN', 'URBAN'),
        ('MANEWADA', 'URBAN', 'URBAN'),
        ('NANDANVAN', 'URBAN', 'URBAN'),
        ('SADAR', 'URBAN', 'URBAN'),
        ('SITABULDI', 'URBAN', 'URBAN'),
        ('TRIMURTI NAGAR', 'URBAN', 'URBAN'),
        ('KATOL', 'RURAL', 'RURAL'),
        ('SAONER', 'RURAL', 'RURAL'),
        ('UMRED', 'RURAL', 'RURAL'),
        ('BUTIBORI', 'MIXED', 'RURAL'),
        ('HINGNA', 'MIXED', 'RURAL'),
        ('KAMPTEE', 'MIXED', 'RURAL'),
        ('UNALLOCATED', 'UNALLOCATED', 'RURAL')
) AS t(subdivision_key, area_type, sop_area_class)
ORDER BY subdivision_key;
