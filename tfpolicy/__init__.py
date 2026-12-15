"""Policy-as-code for Terraform: static checks over HCL, no cloud credentials, no terraform binary."""

from tfpolicy.hcl import Module, load_module
from tfpolicy.rules import RULES, Finding, check_module, check_paths

__all__ = ["RULES", "Finding", "Module", "check_module", "check_paths", "load_module"]
