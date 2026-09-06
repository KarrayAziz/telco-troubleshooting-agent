import unittest

from fault_tool import _configuration_summary, _interface_summary

from network_parsers import (
    find_arp_interface,
    find_description_neighbor,
    find_best_static_route,
    find_outgoing_interface,
    find_vpn_instance,
    find_trunk_members,
    has_interface_ip,
    has_vpn_instance,
    logical_interface_id,
    parse_lldp_neighbors,
    parse_description_neighbors,
    parse_interface_addresses,
    is_physical_interface,
    canonical_interface_name,
)


class StaticRouteParserTests(unittest.TestCase):
    def test_fault_interface_summary_excludes_unrelated_shutdown_ports(self):
        output = """
GE1/0/1 up up 0% 0% 0 0
GE1/0/2 *down down 0% 0% 0 0
"""

        self.assertEqual(
            _interface_summary(output, "GE1/0/1"),
            ["GE1/0/1 up up 0% 0% 0 0"],
        )

    def test_fault_config_summary_scopes_shutdown_to_selected_port(self):
        output = """
interface GE1/0/1
 undo shutdown
#
interface GE1/0/2
 shutdown
#
ip route-static 192.0.2.0 255.255.255.0 198.51.100.1
ospf 1
 area 0
"""

        summary = _configuration_summary(
            output,
            "192.0.2.9",
            "198.51.100.1",
            "GE1/0/1",
        )

        self.assertIn("undo shutdown", summary)
        self.assertNotIn("shutdown", summary)
        self.assertIn(
            "ip route-static 192.0.2.0 255.255.255.0 198.51.100.1",
            summary,
        )
        self.assertIn("ospf 1", summary)

    def test_longest_prefix_match_from_configuration(self):
        output = """
ip route-static 0.0.0.0 0.0.0.0 192.0.2.1
ip route-static 192.168.74.0 255.255.255.0 192.0.2.5
ip route-static 192.168.74.12 255.255.255.252 192.0.2.9
"""

        route = find_best_static_route(output, "192.168.74.13")

        self.assertEqual(route["network"], "192.168.74.12/30")
        self.assertEqual(route["next_hop"], "192.0.2.9")

    def test_next_hop_maps_to_most_specific_local_subnet(self):
        output = """
Interface                   IP Address/Mask    Physical Protocol VPN
GE1/0/5                     192.168.65.133/30  up       up       --
GE1/0/6                     192.168.65.141/30  up       up       --
LoopBack1                   192.168.66.33/32   up       up(s)    --
"""

        interface = find_outgoing_interface(output, "192.168.65.142")

        self.assertEqual(interface, "GE1/0/6")

    def test_local_interface_address_detection_is_exact(self):
        output = "Vlanif10 10.1.1.10/24 up up --"

        self.assertTrue(has_interface_ip(output, "10.1.1.10"))
        self.assertFalse(has_interface_ip(output, "10.1.1.20"))

    def test_arp_entry_maps_ip_to_physical_interface(self):
        output = "10.1.5.1 0000-0000-0060 16 D/50 GE1/0/4"

        self.assertEqual(find_arp_interface(output, "10.1.5.1"), "GE1/0/4")

    def test_arp_with_vpn_column_returns_interface(self):
        output = (
            "10.60.1.2 0ce6-43bb-0000 18 D/BD8050 "
            "Eth-Trunk3.60 vpn5"
        )

        self.assertEqual(
            find_arp_interface(output, "10.60.1.2"),
            "Eth-Trunk3.60",
        )

    def test_trunk_member_from_configuration(self):
        output = """
interface GE1/0/5
 eth-trunk 3
#
interface GE1/0/6
 eth-trunk 4
#
"""

        self.assertEqual(
            find_trunk_members(output, "Eth-Trunk3.60"),
            ["GE1/0/5"],
        )

    def test_full_name_trunk_member_and_description_peer(self):
        config = """
interface GigabitEthernet1/0/3
 eth-trunk 1
#
"""
        descriptions = (
            "GE1/0/3(10G) up up To-PJlAN-01-GE1/0/1"
        )

        members = find_trunk_members(config, "Eth-Trunk1")
        neighbor = find_description_neighbor(descriptions, members[0])

        self.assertEqual(members, ["GigabitEthernet1/0/3"])
        self.assertEqual(neighbor["neighbor_device"], "PJlAN-01")
        self.assertEqual(neighbor["neighbor_interface"], "GE1/0/1")

    def test_parse_up_description_links_only(self):
        output = """
GE1/0/1 up up From-Node-A-GE1/0/2
GE1/0/2 up down To-Node-B-GE1/0/3
GE1/0/3 down down To-Node-C-GE1/0/4
"""

        links = parse_description_neighbors(output)

        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["neighbor_device"], "Node-A")

    def test_parse_huawei_and_cisco_interface_addresses(self):
        output = """
GE1/0/1 192.0.2.1/30 up up --
GigabitEthernet0/0/0/0 198.51.100.1 Up Up default
"""

        self.assertEqual(
            parse_interface_addresses(output),
            {
                "192.0.2.1": "GE1/0/1",
                "198.51.100.1": "GigabitEthernet0/0/0/0",
            },
        )
        self.assertTrue(is_physical_interface("GE1/0/1"))
        self.assertTrue(is_physical_interface("Eth-Trunk1"))
        self.assertFalse(is_physical_interface("Vbdif10"))
        self.assertFalse(is_physical_interface("GE1/0/1.1"))
        self.assertEqual(
            canonical_interface_name("GigabitEthernet1/0/1(10G)"),
            "ge1/0/1",
        )

    def test_logical_interface_and_vpn_mapping(self):
        output = "Vbdif50 10.1.5.1/24 up up vpn5"

        self.assertEqual(logical_interface_id("Vlanif50"), "50")
        self.assertEqual(logical_interface_id("GE1/0/1"), None)
        self.assertEqual(find_vpn_instance(output, "50"), "vpn5")
        self.assertTrue(has_vpn_instance(output, "vpn5"))
        self.assertFalse(has_vpn_instance(output, "vpn1"))

    def test_parse_all_lldp_neighbors(self):
        output = """
GE1/0/0 110 GE1/0/2 Atlas-Prime-01
GE1/0/5 113 GE1/0/4 Hermes-Prime-01
"""

        neighbors = parse_lldp_neighbors(output)

        self.assertEqual(len(neighbors), 2)
        self.assertEqual(neighbors[1]["neighbor_device"], "Hermes-Prime-01")

    def test_verbose_lldp_interface_header_is_not_a_neighbor(self):
        output = """
Interface GigabitEthernet1/0/3 has 1 Neighbors:
Neighbor 1:
    PortIdSubtype: InterfaceName
    PortId: GE1/0/1
"""

        self.assertEqual(parse_lldp_neighbors(output), [])


if __name__ == "__main__":
    unittest.main()
