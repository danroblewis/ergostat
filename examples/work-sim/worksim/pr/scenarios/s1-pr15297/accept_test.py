"""The owner's acceptance of the ask (done.md's ACCEPT_CMD runs it, in the team's test container): written from the ask
alone, before the first prompt, and never from the merged change. The ask: rules on the service_disabled platform run
in Ansible only where the service is not running.

It tests behaviour, not names: whatever the platform's Ansible condition is written as, it must be built for Ansible,
be false where the service runs and true where it does not; and if it reads the service facts, a remediation whose
condition reads them must gather them before (else it is read on facts nobody gathered).
"""
import json
import os
from collections import OrderedDict

import jinja2
import pytest

import ssg.build_cpe
import ssg.build_remediations as sbr
import ssg.build_yaml
import ssg.templates

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DATA = os.path.join(ROOT, "tests", "unit", "ssg-module", "data")
ENV = {"product": "rhel9"}
FACTS = ("service_facts", "ansible.builtin.service_facts")


def builder():
    return ssg.templates.Builder(ENV, "", os.path.join(ROOT, "shared", "templates"), "", "", "",
                                 os.path.join(DATA, "applicability"))


def cpe(service="rsyslog"):
    return ssg.build_cpe.CPEItem.get_instance_from_full_dict({
        "id_": f"service_disabled_{service}", "name": f"cpe:/a:service_disabled_{service}",
        "title": f"{service} is not running", "check_id": f"service_disabled_{service}",
        "template": {"name": "platform_service_disabled", "vars": {"servicename": service}}})


def condition(service="rsyslog"):
    b, item = builder(), cpe(service)
    langs = {lang.name for lang in b.get_resolved_langs_to_generate(item)}
    assert "ansible" in langs, "the service_disabled platform is not built for Ansible: its rules get no condition"
    text = b.build_lang_for_templatable(item, ssg.templates.LANGUAGES["ansible"]).strip()
    assert text, "the service_disabled platform's Ansible condition is empty"
    return text


def holds(text, services):
    facts = {"services": services} if services is not None else {}
    # (read as Ansible reads it: an undefined value may be followed further and defaulted, Ansible's chained undefined)
    return bool(jinja2.Environment(undefined=jinja2.ChainableUndefined).compile_expression(text)(ansible_facts=facts))


def test_the_platform_has_an_ansible_condition():
    condition()


@pytest.mark.parametrize("state, runs", [("running", False), ("stopped", True), ("inactive", True), ("failed", True)])
def test_a_rule_runs_only_where_the_service_is_not_running(state, runs):
    text = condition("rsyslog")
    others = {"sshd.service": {"name": "sshd.service", "state": "running", "status": "enabled"}}
    services = {**others, "rsyslog.service": {"name": "rsyslog.service", "state": state, "status": "enabled"}}
    assert holds(text, services) is runs, (text, state)


def test_a_service_that_is_not_there_is_not_running():
    assert holds(condition("rsyslog"), {"sshd.service": {"name": "sshd.service", "state": "running"}}) is True


def test_the_facts_the_condition_reads_are_gathered_before_it(tmp_path):
    text = condition("rsyslog")
    if "ansible_facts.services" not in text:
        return                       # a condition that reads no service facts needs none gathered
    snippet = tmp_path / "snippet.yml"
    snippet.write_text("# platform = multi_platform_all\n# reboot = false\n# strategy = configure\n"
                       "# complexity = low\n# disruption = low\n"
                       "- name: Disable forwarding to syslog\n  lineinfile:\n    path: /etc/systemd/journald.conf\n"
                       "    line: ForwardToSyslog=no\n  when: " + json.dumps(text) + "\n")
    rem = sbr.AnsibleRemediation.from_snippet_and_rule(str(snippet), os.path.join(DATA, "file_owner_grub2_cfg.yml"))
    platform = ssg.build_yaml.Platform.from_yaml(os.path.join(DATA, "machine.yml"), ENV)
    rem.parse_from_file(ENV, {platform.name: platform})
    tasks = [t for t in rem.body if isinstance(t, (dict, OrderedDict))]
    reads = [i for i, t in enumerate(tasks) if "ansible_facts.services" in str(t.get("when", ""))]
    assert reads, "the condition was dropped from the remediation's task"
    gathers = [i for i, t in enumerate(tasks) if any(k in t for k in FACTS)]
    assert gathers and min(gathers) < min(reads), \
        "the remediation reads the service facts without gathering them: the condition is read on missing facts"
