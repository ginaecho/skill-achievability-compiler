-- Top two genres by revenue per billing country, invoices in [2021-01-01, 2022-01-01).
WITH period_lines AS (
    -- Filter invoices by date first; InvoiceDate is ISO-8601 text, so string
    -- comparison gives a correct half-open range.
    SELECT
        inv.BillingCountry AS country,
        trk.GenreId        AS genre_id,
        -- Round each line's unit price to whole cents before multiplying,
        -- so floating-point prices (e.g. 0.99) never accumulate error.
        CAST(ROUND(line.UnitPrice * 100) AS INTEGER) * line.Quantity AS line_cents,
        line.Quantity      AS quantity
    FROM Invoice AS inv
    INNER JOIN InvoiceLine AS line ON line.InvoiceId = inv.InvoiceId
    INNER JOIN Track AS trk ON trk.TrackId = line.TrackId
    WHERE inv.InvoiceDate >= '2021-01-01'
      AND inv.InvoiceDate <  '2022-01-01'
),
country_genre AS (
    SELECT
        country,
        genre_id,
        SUM(line_cents) AS revenue_cents,
        SUM(quantity)   AS units  -- units sold, not number of line rows
    FROM period_lines
    GROUP BY country, genre_id
),
ranked AS (
    SELECT
        cg.country,
        cg.genre_id,
        gen.Name AS genre,
        cg.revenue_cents,
        cg.units,
        -- ROW_NUMBER gives distinct ranks; ties go to the smaller GenreId.
        ROW_NUMBER() OVER (
            PARTITION BY cg.country
            ORDER BY cg.revenue_cents DESC, cg.genre_id ASC
        ) AS country_rank
    FROM country_genre AS cg
    INNER JOIN Genre AS gen ON gen.GenreId = cg.genre_id
)
SELECT
    CAST(country AS TEXT)          AS country,
    CAST(genre_id AS INTEGER)      AS genre_id,
    CAST(genre AS TEXT)            AS genre,
    CAST(revenue_cents AS INTEGER) AS revenue_cents,
    CAST(units AS INTEGER)         AS units,
    CAST(country_rank AS INTEGER)  AS country_rank
FROM ranked
WHERE country_rank <= 2
ORDER BY country ASC, country_rank ASC
