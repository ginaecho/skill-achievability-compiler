-- Top two genres by revenue per billing country for invoices dated in 2021.
WITH period_invoices AS (
    -- Filter invoices first; InvoiceDate is ISO-8601 text, so string comparison
    -- gives a half-open range [2021-01-01, 2022-01-01).
    SELECT
        inv.InvoiceId,
        inv.BillingCountry
    FROM Invoice AS inv
    WHERE inv.InvoiceDate >= '2021-01-01'
      AND inv.InvoiceDate <  '2022-01-01'
),
country_genre_sales AS (
    SELECT
        inv.BillingCountry AS country,
        trk.GenreId        AS genre_id,
        gen.Name           AS genre,
        -- Round each line's unit price to whole cents before multiplying,
        -- so float storage of UnitPrice cannot leak into the totals.
        SUM(CAST(ROUND(line.UnitPrice * 100) AS INTEGER) * line.Quantity) AS revenue_cents,
        SUM(line.Quantity) AS units
    FROM period_invoices AS inv
    INNER JOIN InvoiceLine AS line ON line.InvoiceId = inv.InvoiceId
    INNER JOIN Track       AS trk  ON trk.TrackId    = line.TrackId
    INNER JOIN Genre       AS gen  ON gen.GenreId    = trk.GenreId
    GROUP BY inv.BillingCountry, trk.GenreId
),
ranked AS (
    SELECT
        country,
        genre_id,
        genre,
        revenue_cents,
        units,
        -- ROW_NUMBER (not RANK) gives distinct ranks; ties go to the smaller GenreId.
        ROW_NUMBER() OVER (
            PARTITION BY country
            ORDER BY revenue_cents DESC, genre_id ASC
        ) AS country_rank
    FROM country_genre_sales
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
ORDER BY country ASC, country_rank ASC;
