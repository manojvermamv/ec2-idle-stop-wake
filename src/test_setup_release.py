"""Regression checks for the read-only setup discovery script."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


DISCOVER = Path(__file__).with_name("discover.sh")


AWS = """#!/usr/bin/env bash
set -eu
shift 3 # --region, its value, and --no-cli-pager
case "$1 $2" in
    "ec2 describe-instances")
        if [[ $* == *RootDeviceType* ]]; then
            printf 'ebs\\tNone\\tami-test\\tNone\\t%s\\trunning\\tenabled\\tNone\\tt3.micro\\tx86_64' "$PUBLIC_IPV4"
            [[ $* != *VpcId* ]] || printf '\\tvpc-instance\\t%s' "$IPV6_COUNT"
            printf '\\n'
        else
            [[ $READ_GROUPS == yes ]] || exit 1
            printf 'sg-instance\\n'
        fi
        ;;
    "ec2 describe-images") echo 'test image' ;;
    "ec2 describe-instance-attribute"|"ec2 describe-instance-types") echo False ;;
    "ec2 describe-tags"|"ec2 describe-addresses") echo None ;;
    "ec2 describe-security-groups") printf '%s\\n' "$SSH_RULES" ;;
    "ec2 describe-security-group-rules") echo 0 ;;
    "ec2 describe-instance-connect-endpoints")
        [[ $ENDPOINT_VPC != denied ]] || exit 1
        if [[ $ENDPOINT_VPC != none && ( $* != *Name=vpc-id,Values=* || $* == *"Name=vpc-id,Values=$ENDPOINT_VPC"* ) ]]; then
            echo eice-example
        fi
        ;;
    *) exit 1 ;;
esac
"""


class DiscoveryTests(unittest.TestCase):
    def discover(self, **answers):
        with tempfile.TemporaryDirectory() as folder:
            aws = Path(folder, "aws")
            aws.write_text(AWS, encoding="utf-8")
            aws.chmod(0o755)
            env = dict(os.environ, PATH=f"{folder}:{os.environ['PATH']}", PUBLIC_IPV4="None",
                       IPV6_COUNT="0", SSH_RULES="", ENDPOINT_VPC="none", READ_GROUPS="yes")
            env.update(answers)
            result = subprocess.run(
                ["bash", str(DISCOVER), "--instance", "i-example", "--region", "us-east-1"],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_ipv4_rule_without_public_ipv4_does_not_imply_public_ssh(self):
        report = self.discover(SSH_RULES="0.0.0.0/0\t\t")
        self.assertIn("Public SSH: no public address", report)
        self.assertNotIn("open to the whole internet", report)

    def test_ipv6_rule_requires_an_ipv6_address(self):
        report = self.discover(PUBLIC_IPV4="198.51.100.14", SSH_RULES="\t::/0\t")
        self.assertIn("Public SSH: no matching inbound TCP port 22 rule", report)
        self.assertNotIn("open to the whole internet", report)

    def test_public_ip_and_ingress_are_only_evidence_of_a_possible_route(self):
        report = self.discover(PUBLIC_IPV4="198.51.100.14", SSH_RULES="0.0.0.0/0\t\t")
        self.assertIn("Public SSH: UNCONFIRMED", report)
        self.assertIn("TCP port 22 ingress allows all IPv4 sources", report)

    def test_endpoint_in_another_vpc_does_not_count_for_this_instance(self):
        report = self.discover(ENDPOINT_VPC="vpc-other")
        self.assertIn("Instance Connect Endpoints in vpc-instance: none", report)
        self.assertIn("No public SSH candidate or Instance Connect Endpoint", report)

    def test_endpoint_in_instance_vpc_still_requires_connection_check(self):
        report = self.discover(ENDPOINT_VPC="vpc-instance")
        self.assertIn("eice-example (SSH access unconfirmed)", report)

    def test_unreadable_endpoints_are_not_reported_absent(self):
        report = self.discover(ENDPOINT_VPC="denied")
        self.assertIn("Instance Connect Endpoints in vpc-instance: UNKNOWN", report)
        self.assertNotIn("No public SSH candidate or Instance Connect Endpoint", report)

    def test_unreadable_group_membership_leaves_public_ssh_unknown(self):
        report = self.discover(PUBLIC_IPV4="198.51.100.14", READ_GROUPS="no")
        self.assertIn("Public SSH: UNKNOWN", report)
        self.assertIn("instance security groups", report)
