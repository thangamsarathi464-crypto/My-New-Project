-- Run this ONCE in MySQL Workbench (database: electronics_db).
-- It adds the table that records every stock change (who, when, how much).

USE electronics_db;

CREATE TABLE IF NOT EXISTS stock_log (
    log_id          INT AUTO_INCREMENT PRIMARY KEY,
    stock_id        INT NOT NULL,
    changed_by      VARCHAR(50) NOT NULL,
    action          VARCHAR(10) NOT NULL,      -- new / add / remove
    quantity_change INT NOT NULL,
    quantity_before INT NOT NULL,
    quantity_after  INT NOT NULL,
    changed_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_stock_log_stock (stock_id)
);
