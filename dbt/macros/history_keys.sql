{# Keys for change detection in stg_register_tracked: two texts with one key are one value for
   history. The rules cover the forms in the 14 real captures to 2026-10-20; a new form opens
   rows until a rule covers it. dbt/tests/warn_mass_change_on_one_column.sql warns when one column
   changes for a large share of projects between the last two captures (vars
   mass_change_min_share and mass_change_min_projects). #}

{# The title without its trailing compilation suffix. Dash spacing and the Native Species wording
   are spelling. Each of the two Variation titles resolves to the determination it varies. #}
{% macro determination_key(col) -%}
    regexp_replace(
        regexp_replace(
            trim(regexp_replace(
                replace(
                    regexp_replace(
                        regexp_replace({{ col }}, '\s*\(Compilation No\.?\s*\d+\)\s*$', ''),
                        '\s+-\s*|\s*-\s+', '-', 'g'
                    ),
                    'Native Species', 'Native Tree Species'
                ),
                '\s+', ' ', 'g'
            )),
            'Animal Effluent Management\) Methodology Determination Variation 2022$',
            'Animal Effluent Management) Methodology Determination 2019'
        ),
        'Coal Mine Waste Gas\) Methodology Determination Variation 2021$',
        'Coal Mine Waste Gas) Methodology Determination 2015'
    )
{%- endmacro %}

{# The number in a compilation suffix as text; null for a title with no suffix. #}
{% macro compilation_number(col) -%}
    nullif(regexp_extract({{ col }}, 'Compilation No\.?\s*(\d+)', 1), '')
{%- endmacro %}

{# The words of a name as a sorted multiset, with one spelling of the legal form. No dedupe, so a
   repeated word is a change of words. Letters and digits of any script are kept and accents are
   not stripped, so names that differ only in a non-ASCII letter stay distinct. The legal-form and
   'and' rules act on whole words after the split, since regex \b is ASCII-only. Null stays null. #}
{% macro name_key(col) -%}
    array_to_string(
        list_sort(
            list_filter(
                list_transform(
                    string_split_regex(
                        regexp_replace(lower({{ col }}), '[^\p{L}\p{N}]+', ' ', 'g'),
                        '\s+'
                    ),
                    lambda word: case word
                        when 'proprietary' then 'pty'
                        when 'limited' then 'ltd'
                        else word
                    end
                ),
                lambda word: word not in ('', 'and')
            )
        ),
        ' '
    )
{%- endmacro %}

{% macro method_type_key(col) -%}
    case when {{ col }} = 'Savanna Burning' then 'Savanna Fire Management' else {{ col }} end
{%- endmacro %}
