


select * from users;
select * from categories;
show tables;
select * from PRODUCTS;

UPDATE USERS
SET ROLE = 'ADMIN'
WHERE EMAIL = 'sakethreddy.kallepu@gmail.com'
  AND IS_ACTIVE = TRUE
  AND IS_VERIFIED = TRUE;

#Creating Categories table 
  CREATE TABLE IF NOT EXISTS CATEGORIES (
    NAME VARCHAR(50) PRIMARY KEY
);
DESC Categories;

#To include categories from products table into categorirs table
INSERT IGNORE INTO CATEGORIES (NAME)
SELECT DISTINCT TRIM(CATEGORY)
FROM PRODUCTS
WHERE CATEGORY IS NOT NULL
  AND TRIM(CATEGORY) <> '';

select * from categories;