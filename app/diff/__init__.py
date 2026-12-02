from __future__ import annotations

from app.diff.words import (  # noqa: F401
    MAX_DIFF_CELLS,
    MAX_DIFF_WORDS,
    _token_pair,
    word_diff,
    word_tokens,
)
from app.diff.lookup import (  # noqa: F401
    _coded_courses,
    course_key,
    find_course,
)
from app.diff.ilo_links import (  # noqa: F401
    _curriculum_scope,
    ilo_coupling_diff,
)
from app.diff.assessments import (  # noqa: F401
    _diff_assessments,
    _paired_assessments,
)
from app.diff.snapshots import (  # noqa: F401
    _has_year,
    _side_labels,
    dump_academic_year,
    sides_reversed,
    snapshot_year,
)
from app.diff.markdown import (  # noqa: F401
    _md_cell,
    _md_value,
    md_escape,
    to_markdown,
)
from app.diff.matrices import (  # noqa: F401
    course_coupling_diff,
)
from app.diff.course import (  # noqa: F401
    course_diff,
)
from app.diff.pairs import (  # noqa: F401
    default_diff_pair,
    ordered_pair,
    snapshot_pair_diff,
    snapshots_with_course,
)
from app.diff.values import (  # noqa: F401
    field_display_name,
    resolve_value,
    value_pair,
)
