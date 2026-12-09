-- Top two genres by revenue per billing country, invoices in [2021-01-01, 2022-01-01).
WITH period_lines AS (
    -- Filter invoices by date first; half-open range works on ISO-8601 text dates.
    SELECT
        inv.BillingCountry AS country,
        trk.GenreId        AS genre_id,
        -- Round the unit price to whole cents before multiplying, so sums stay exact integers.
        CAST(ROUND(line.UnitPrice * 100) AS INTEGER) * line.Quantity AS line_cents,
        line.Quantity      AS quantity
    FROM Invoice AS inv
    INNER JOIN InvoiceLine AS line ON line.InvoiceId = inv.InvoiceId
    INNER JOIN Track       AS trk  ON trk.TrackId = line.TrackId
    WHERE inv.InvoiceDate >= '2021-01-01'
      AND inv.InvoiceDate <  '2022-01-01'
),
country_genre AS (
    SELECT
        country,
        genre_id,
        SUM(line_cents) AS revenue_cents,
        SUM(quantity)   AS units
    FROM period_lines
    GROUP BY country, genre_id
),
ranked AS (
    SELECT
        country,
        genre_id,
        revenue_cents,
        units,
        -- ROW_NUMBER gives distinct ranks; ties go to the smaller GenreId.
        ROW_NUMBER() OVER (
            PARTITION BY country
            ORDER BY revenue_cents DESC, genre_id ASC
        ) AS country_rank
    FROM country_genre
)
SELECT
    CAST(rnk.country AS TEXT)          AS country,
    CAST(rnk.genre_id AS INTEGER)      AS genre_id,
    CAST(gen.Name AS TEXT)             AS genre,
    CAST(rnk.revenue_cents AS INTEGER) AS revenue_cents,
    CAST(rnk.units AS INTEGER)         AS units,
    CAST(rnk.country_rank AS INTEGER)  AS country_rank
FROM ranked AS rnk
INNER JOIN Genre AS gen ON gen.GenreId = rnk.genre_id
WHERE rnk.country_rank <= 2
ORDER BY rnk.country ASC, rnk.country_rank ASC
