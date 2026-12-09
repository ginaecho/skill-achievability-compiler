WITH genre_sales AS (
    SELECT
        i.BillingCountry AS country,
        t.GenreId AS genre_id,
        g.Name AS genre,
        SUM(CAST(ROUND(il.UnitPrice * 100) AS INTEGER) * il.Quantity) AS revenue_cents,
        SUM(il.Quantity) AS units
    FROM Invoice AS i
    JOIN InvoiceLine AS il ON il.InvoiceId = i.InvoiceId
    JOIN Track AS t ON t.TrackId = il.TrackId
    JOIN Genre AS g ON g.GenreId = t.GenreId
    WHERE i.InvoiceDate >= '2021-01-01'
      AND i.InvoiceDate < '2022-01-01'
    GROUP BY i.BillingCountry, t.GenreId
),
ranked AS (
    SELECT
        country,
        genre_id,
        genre,
        revenue_cents,
        units,
        ROW_NUMBER() OVER (
            PARTITION BY country
            ORDER BY revenue_cents DESC, genre_id ASC
        ) AS country_rank
    FROM genre_sales
)
SELECT
    CAST(country AS TEXT) AS country,
    CAST(genre_id AS INTEGER) AS genre_id,
    CAST(genre AS TEXT) AS genre,
    CAST(revenue_cents AS INTEGER) AS revenue_cents,
    CAST(units AS INTEGER) AS units,
    CAST(country_rank AS INTEGER) AS country_rank
FROM ranked
WHERE country_rank <= 2
ORDER BY country ASC, country_rank ASC;
