# Chinese full-text search for Message.content (issue #16).
#
# This migration installs the zhparser extension, defines a ``chinese`` text
# search configuration backed by it, adds a GIN-indexed ``search_vector`` column
# to Message, keeps it in sync with a trigger, and backfills existing rows.
#
# ``search_vector`` is maintained entirely in the database (a generated column is
# not possible because ``to_tsvector(regconfig, text)`` is STABLE, not
# IMMUTABLE), so a BEFORE INSERT/UPDATE trigger recomputes it instead.

import django.contrib.postgres.indexes
import django.contrib.postgres.search
from django.contrib.postgres.operations import CreateExtension
from django.db import migrations

# Map every zhparser token type except punctuation (``w``) onto the ``simple``
# dictionary so as many tokens as possible become searchable lexemes — including
# pronouns, adverbs, numerals, time words, names, and unknown words (``x``).
# This favours recall: combined with the multi-segmentation GUCs (see settings,
# DATABASES OPTIONS), it lets staff find single characters and minor words, at
# the cost of indexing some low-signal tokens. Punctuation carries no search
# value and is left unmapped.
CREATE_CHINESE_CONFIG = """
CREATE TEXT SEARCH CONFIGURATION chinese (PARSER = zhparser);
ALTER TEXT SEARCH CONFIGURATION chinese
    ADD MAPPING FOR a,b,c,d,e,f,g,h,i,j,k,l,m,n,o,p,q,r,s,t,u,v,x,y,z
    WITH simple;
"""

DROP_CHINESE_CONFIG = "DROP TEXT SEARCH CONFIGURATION IF EXISTS chinese;"

CREATE_SEARCH_VECTOR_TRIGGER = """
CREATE FUNCTION conversations_message_search_vector_update()
    RETURNS trigger AS $$
BEGIN
    NEW.search_vector := to_tsvector('chinese', COALESCE(NEW.content, ''));
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER message_search_vector_trigger
    BEFORE INSERT OR UPDATE OF content ON conversations_message
    FOR EACH ROW EXECUTE FUNCTION conversations_message_search_vector_update();
"""

DROP_SEARCH_VECTOR_TRIGGER = """
DROP TRIGGER IF EXISTS message_search_vector_trigger ON conversations_message;
DROP FUNCTION IF EXISTS conversations_message_search_vector_update();
"""

# Populate existing rows once; future writes are handled by the trigger.
BACKFILL_SEARCH_VECTOR = """
UPDATE conversations_message
SET search_vector = to_tsvector('chinese', COALESCE(content, ''))
WHERE search_vector IS NULL;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('conversations', '0003_scenario_unique_default'),
    ]

    operations = [
        CreateExtension('zhparser'),
        migrations.RunSQL(
            sql=CREATE_CHINESE_CONFIG,
            reverse_sql=DROP_CHINESE_CONFIG,
        ),
        migrations.AddField(
            model_name='message',
            name='search_vector',
            field=django.contrib.postgres.search.SearchVectorField(editable=False, null=True, verbose_name='search vector'),
        ),
        migrations.AddIndex(
            model_name='message',
            index=django.contrib.postgres.indexes.GinIndex(fields=['search_vector'], name='message_search_vector_gin'),
        ),
        migrations.RunSQL(
            sql=CREATE_SEARCH_VECTOR_TRIGGER,
            reverse_sql=DROP_SEARCH_VECTOR_TRIGGER,
        ),
        migrations.RunSQL(
            sql=BACKFILL_SEARCH_VECTOR,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
