"""Expose the shared synthetic fixture to the software checks."""

from retail_intelligence.data.demo import RUN as RUN
from retail_intelligence.data.demo import main
from retail_intelligence.data.demo import write_fixture as write_fixture
from retail_intelligence.data.demo import write_rows as write_rows

if __name__ == "__main__":
    main()
