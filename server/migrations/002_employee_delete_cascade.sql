-- Deleting an employee deletes their enrolled devices. Device-linked records
-- (activity intervals and screenshot metadata) already cascade from devices.
ALTER TABLE devices
    DROP CONSTRAINT IF EXISTS devices_employee_fk;

ALTER TABLE devices
    ADD CONSTRAINT devices_employee_fk
    FOREIGN KEY (org_id, employee_id)
    REFERENCES employees (org_id, employee_id)
    ON DELETE CASCADE;
