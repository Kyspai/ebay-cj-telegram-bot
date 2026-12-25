from __future__ import annotations

import base64
from typing import Any, Dict, List, Optional

import requests


class EbayClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        env: str = "production",
        dry_run: bool = True,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.dry_run = dry_run
        self.base_url = (
            "https://api.sandbox.ebay.com"
            if env == "sandbox"
            else "https://api.ebay.com"
        )
        self._access_token: Optional[str] = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.refresh_token)

    def _get_token(self) -> str:
        if self._access_token:
            return self._access_token
        raw = f"{self.client_id}:{self.client_secret}".encode("utf-8")
        basic = base64.b64encode(raw).decode("ascii")
        resp = requests.post(
            f"{self.base_url}/identity/v1/oauth2/token",
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "grant_type": "refresh_token",
                "refresh_token": self.refresh_token,
                "scope": "https://api.ebay.com/oauth/api_scope/sell.fulfillment",
            },
            timeout=20,
        )
        resp.raise_for_status()
        self._access_token = resp.json()["access_token"]
        return self._access_token

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self._get_token()}",
            "Content-Type": "application/json",
        }

    def fetch_new_orders(self) -> List[Dict[str, Any]]:
        """
        Kargolanmamis yeni eBay siparislerini ceker.
        DRY_RUN modunda test amacli tek bir sahte siparis dondurur.
        """
        if self.dry_run or not self.configured:
            return [
                {
                    "orderId": "TEST-12-34567-89001",
                    "orderTotalUsd": 21.99,
                    "lineItems": [
                        {
                            "lineItemId": "10001",
                            "sku": "PACKING-CUBE-6-GRAY",
                            "quantity": 1,
                        }
                    ],
                    "shippingAddress": {
                        "fullName": "TEST BUYER",
                        "addressLine1": "123 Example St",
                        "addressLine2": "",
                        "city": "Austin",
                        "stateOrProvince": "TX",
                        "postalCode": "78701",
                        "countryCode": "US",
                        "phoneNumber": "5550100100",
                    },
                }
            ]

        resp = requests.get(
            f"{self.base_url}/sell/fulfillment/v1/order",
            headers=self._headers(),
            # eBay sadece {NOT_STARTED|IN_PROGRESS} veya {FULFILLED|IN_PROGRESS} kombinasyonlarini kabul eder
            params={"filter": "orderfulfillmentstatus:{NOT_STARTED|IN_PROGRESS}", "limit": 25},
            timeout=25,
        )
        resp.raise_for_status()
        raw_orders = resp.json().get("orders", [])
        normalized: List[Dict[str, Any]] = []
        for order in raw_orders:
            total = float(order.get("pricingSummary", {}).get("total", {}).get("value", 0.0))
            instructions = order.get("fulfillmentStartInstructions", [])
            ship_to = instructions[0].get("shippingStep", {}).get("shipTo", {}) if instructions else {}
            contact = ship_to.get("contactAddress", {})
            phone = ship_to.get("primaryPhone", {}).get("phoneNumber", "0000000000")

            line_items = [
                {
                    "lineItemId": str(item.get("lineItemId", "")),
                    "sku": str(item.get("sku", "")).strip(),
                    "quantity": int(item.get("quantity", 1)),
                }
                for item in order.get("lineItems", [])
            ]
            normalized.append(
                {
                    "orderId": str(order.get("orderId", "")),
                    "orderTotalUsd": total,
                    "lineItems": line_items,
                    "shippingAddress": {
                        "fullName": str(ship_to.get("fullName", "")),
                        "addressLine1": str(contact.get("addressLine1", "")),
                        "addressLine2": str(contact.get("addressLine2", "")),
                        "city": str(contact.get("city", "")),
                        "stateOrProvince": str(contact.get("stateOrProvince", "")),
                        "postalCode": str(contact.get("postalCode", "")),
                        "countryCode": str(contact.get("countryCode", "US")),
                        "phoneNumber": str(phone),
                    },
                }
            )
        return normalized

    def upload_tracking(
        self,
        ebay_order_id: str,
        line_items: List[Dict[str, Any]],
        tracking_number: str,
        carrier_code: str = "OTHER",
    ) -> None:
        if self.dry_run or not self.configured:
            print(f"[DRY_RUN][EBAY] Tracking yukleme simule edildi: {tracking_number}")
            return
        body = {
            "lineItems": [
                {"lineItemId": item["lineItemId"], "quantity": item["quantity"]}
                for item in line_items
            ],
            "trackingNumber": tracking_number,
            "shippingCarrierCode": carrier_code,
        }
        resp = requests.post(
            f"{self.base_url}/sell/fulfillment/v1/order/{ebay_order_id}/shipping_fulfillment",
            headers=self._headers(),
            json=body,
            timeout=25,
        )
        resp.raise_for_status()
