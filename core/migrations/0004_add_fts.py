from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_orderitem_config_confirmed_orderitem_variant_and_more'),
    ]

    operations = [
        migrations.RunSQL("""
            ALTER TABLE core_orderitem ADD COLUMN notes_fts tsvector;
            
            CREATE OR REPLACE FUNCTION update_orderitem_fts() RETURNS trigger AS $$
            BEGIN
                NEW.notes_fts := to_tsvector('russian', COALESCE(NEW.notes, ''));
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            
            CREATE TRIGGER orderitem_fts_update
                BEFORE INSERT OR UPDATE ON core_orderitem
                FOR EACH ROW
                EXECUTE FUNCTION update_orderitem_fts();
            
            UPDATE core_orderitem SET notes_fts = to_tsvector('russian', COALESCE(notes, ''));
            
            CREATE INDEX idx_orderitem_notes_fts ON core_orderitem USING gin(notes_fts);
        """, """
            DROP INDEX IF EXISTS idx_orderitem_notes_fts;
            DROP TRIGGER IF EXISTS orderitem_fts_update ON core_orderitem;
            DROP FUNCTION IF EXISTS update_orderitem_fts;
            ALTER TABLE core_orderitem DROP COLUMN IF EXISTS notes_fts;
        """),
    ]