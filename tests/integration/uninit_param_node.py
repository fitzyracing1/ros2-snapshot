"""Node with a declared-but-uninitialized parameter (regression for #fix/param-nan-and-unreadable).

rclcpp/rclpy refuse to return such a parameter, and a get_parameters request
that includes it fails as a whole, which used to make *all* of the node's
parameters unreadable in a snapshot.
"""
import rclpy
from rclpy.parameter import Parameter

rclpy.init()
node = rclpy.create_node("uninit_params")
node.declare_parameter("needs_value", Parameter.Type.DOUBLE)  # typed, no default
node.declare_parameter("speed", 1.5)
node.declare_parameter("limit", float("nan"))
rclpy.spin(node)
