# MCP Bridge on the local self-managed Omni Gateway, generated from the Orders REST API in Exchange.
# Credentials: TF_VAR_client_id / TF_VAR_client_secret from ~/.mcp-demo/anypoint.env (see scripts/apply_bridge.sh).
# State stays in this folder and is ignored by Git.

terraform {
  required_providers {
    anypoint = {
      source = "mulesoft/anypoint"
    }
  }
}

variable "client_id" {
  type      = string
  sensitive = true
}
variable "client_secret" {
  type      = string
  sensitive = true
}
variable "organization_id" { type = string }
variable "environment_id" { type = string }
variable "gateway_id" { type = string }
variable "backend_url" { type = string }
variable "orders_asset_id" {
  type    = string
  default = "mcp-security-orders-api-spec"
}
variable "orders_asset_version" {
  type    = string
  default = "1.0.0"
}

provider "anypoint" {
  client_id     = var.client_id
  client_secret = var.client_secret
}

locals {
  order_id_schema = jsonencode({
    type       = "object"
    required   = ["orderId"]
    properties = { orderId = { type = "string", pattern = "^ORD-[0-9]{3}$", description = "Order id, for example ORD-101" } }
  })
}

resource "anypoint_mcp_bridge" "orders" {
  organization_id = var.organization_id
  environment_id  = var.environment_id
  gateway_id      = var.gateway_id
  mcp_asset_name  = "orders-mcp"
  port            = 8081
  base_path       = "mcp"
  instance_label  = "orders-mcp-local"

  source_apis = [{
    label        = "orders-api"
    upstream_uri = "${var.backend_url}/api"
    asset_id     = var.orders_asset_id
    version      = var.orders_asset_version
    tools = [
      {
        name        = "list_orders"
        method      = "GET"
        path        = "/orders"
        description = "List all synthetic orders with their status."
      },
      {
        name         = "get_order"
        method       = "GET"
        path         = "/orders/{orderId}"
        description  = "Get one order by id, including its status and cancellation count."
        input_schema = local.order_id_schema
      },
      {
        name         = "get_shipment"
        method       = "GET"
        path         = "/orders/{orderId}/shipment"
        description  = "Get the shipment status of one order."
        input_schema = local.order_id_schema
      },
      {
        name          = "cancel_order"
        method        = "POST"
        path          = "/orders/{orderId}/cancel"
        description   = "Cancel an order that has not shipped. Requires an Idempotency-Key so a retry never cancels twice."
        header_params = ["Idempotency-Key"]
      },
    ]
  }]
}

output "bridge_id" { value = anypoint_mcp_bridge.orders.id }
# The provider exposes no proxy URI attribute; it is http://<gateway host>:<port>/<base_path>.
output "proxy_uri" { value = "http://localhost:${anypoint_mcp_bridge.orders.port}/${anypoint_mcp_bridge.orders.base_path}" }
output "asset_id" { value = anypoint_mcp_bridge.orders.asset_id }
output "status" { value = anypoint_mcp_bridge.orders.status }
