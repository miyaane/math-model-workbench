"""Compatibility entry point for transactional case import."""
import case_import
from case_import import ROOT, TOOL_FILES


def initialize_case(source, name, workspace=None, **kwargs):
    return case_import.initialize_case(source, name, ROOT if workspace is None else workspace, **kwargs)


def main():
    return case_import.main(workspace=ROOT)

if __name__ == '__main__':
    main()
