from __future__ import annotations

from typing import Any, Dict, Optional

import requests

CJ_BASE_URL = "https://developers.cjdropshipping.com/api2.0/v1"

# eBay VTR (Valid Tracking Rate) icin tasiyici adi eslestirmesi
EBAY_CARRIER_MAP = {
    "usps": "USPS",
    "ups": "UPS",
    "fedex": "FEDEX",
    "dhl": "DHL",
    "yunexpress": "YUNEXPRESS",
    "yun express": "YUNEXPRESS",
    "royal mail": "ROYAL_MAIL",
    "canada post": "CANADA_POST",
}


def map_ebay_carrier(raw_carrier: str) -> str:
    lower = raw_carrier.strip().lower()
    for key, code in EBAY_CARRIER_MAP.items():
        if key in lower:
            return code
    return "OTHER"


def is_internal_cj_tracking(track_num: str) -> bool:
    """CJ'in ilk urettigi CJP...YQ gibi dahili numaralar eBay'de VTR hatasi yaratabilir."""
    t = track_num.strip().upper()
    return t.startswith("CJP") or t.startswith("CJ")


class CJClient:
    def __init__(self, api_key: str, dry_run: bool = True) -> None:
        self.api_key = api_key
        self.dry_run = dry_run
        self._access_token: Optional[str] = None

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _get_token(self) -> str:
        if self._access_token:
            return self._access_token
        resp = requests.post(
            f"{CJ_BASE_URL}/authentication/getAccessToken",
            json={"apiKey": self.api_key},
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("result"):
            raise RuntimeError(f"CJ token hatasi: {data.get('message')}")
        self._access_token = data["data"]["accessToken"]
        return self._access_token

    def _headers(self) -> Dict[str, str]:
        return {
            "CJ-Access-Token": self._get_token(),
            "Content-Type": "application/json",
        }

    def estimate_order_cost(
        self,
        cj_vid: str,
        quantity: int,
        dest_country: str,
        preferred_logistic: str,
        fallback_cost_usd: float,
    ) -> Dict[str, Any]:
        """
        Guncel CJ urun + kargo maliyetini dondurur.
        DRY_RUN veya apiKey/vid eksikse guvenli tahmini deger dondurur.
        """
        if self.dry_run or not self.configured or not cj_vid:
            return {
                "product_usd": round(fallback_cost_usd * 0.25, 2),
                "shipping_usd": round(fallback_cost_usd * 0.75, 2),
                "total_usd": round(fallback_cost_usd, 2),
                "logistic_name": preferred_logistic or "Estimated",
                "estimated": True,
            }

        # 1) Variant fiyatini sorgula
        p_resp = requests.get(
            f"{CJ_BASE_URL}/product/variant/queryByVid",
            headers=self._headers(),
            params={"vid": cj_vid},
            timeout=20,
        )
        p_resp.raise_for_status()
        p_data = p_resp.json().get("data") or {}
        unit_price = float(p_data.get("variantSellPrice", 0.0))
        product_usd = round(unit_price * quantity, 2)

        # 2) Kargo ucretini sorgula
        f_resp = requests.post(
            f"{CJ_BASE_URL}/logistic/freightCalculate",
            headers=self._headers(),
            json={
                "startCountryCode": "CN",
                "endCountryCode": dest_country,
                "products": [{"quantity": quantity, "vid": cj_vid}],
            },
            timeout=25,
        )
        f_resp.raise_for_status()
        options = f_resp.json().get("data") or []
        if not options:
            raise RuntimeError(f"CJ kargo secenegi donmedi ({dest_country}).")

        chosen = None
        if preferred_logistic:
            for opt in options:
                if preferred_logistic.lower() in str(opt.get("logisticName", "")).lower():
                    chosen = opt
                    break
        if chosen is None:
            chosen = min(options, key=lambda o: float(o.get("logisticPrice", 999999)))

        shipping_usd = round(float(chosen.get("logisticPrice", 0.0)), 2)
        return {
            "product_usd": product_usd,
            "shipping_usd": shipping_usd,
            "total_usd": round(product_usd + shipping_usd, 2),
            "logistic_name": chosen.get("logisticName", "Standard"),
            "estimated": False,
        }

    def create_order(
        self,
        ebay_order_id: str,
        shipping_address: Dict[str, str],
        cj_vid: str,
        quantity: int,
        logistic_name: str,
        pay_type: int = 2,
    ) -> Dict[str, Any]:
        """
        CJ Open API createOrderV2 cagrisi.
        pay_type: 2 = bakiye (auto-pay kapaliysa sadece siparis olustur/manuel odeme icin CJ API davranisini kontrol edin).
        """
        if self.dry_run or not self.configured:
            return {
                "simulated": True,
                "cj_order_id": f"DRYRUN-CJ-{ebay_order_id[-6:]}",
                "status": "SIMULATED_CREATED",
            }
        if not cj_vid:
            raise ValueError("config.yaml icinde cj_vid bos. Gercek siparis icin CJ variantId girilmeli.")

        payload = {
            "orderNumber": ebay_order_id,
            "shippingZip": shipping_address["postalCode"],
            "shippingCountryCode": shipping_address["countryCode"],
            "shippingCountry": shipping_address.get("countryName", shipping_address["countryCode"]),
            "shippingProvince": shipping_address["stateOrProvince"],
            "shippingCity": shipping_address["city"],
            "shippingAddress": shipping_address["addressLine1"],
            "shippingAddress2": shipping_address.get("addressLine2", ""),
            "shippingCustomerName": shipping_address["fullName"],
            "shippingPhone": shipping_address.get("phoneNumber", "0000000000"),
            "fromCountryCode": "CN",
            "logisticName": logistic_name,
            "payType": pay_type,
            "products": [{"vid": cj_vid, "quantity": quantity}],
        }
        resp = requests.post(
            f"{CJ_BASE_URL}/shopping/order/createOrderV2",
            headers=self._headers(),
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("result"):
            raise RuntimeError(f"CJ siparis olusturma hatasi: {data.get('message')}")
        return {
            "simulated": False,
            "cj_order_id": str(data.get("data", {}).get("orderId", "")),
            "status": "CREATED",
        }

    def get_tracking(self, cj_order_id: str) -> Optional[Dict[str, str]]:
        if self.dry_run or not self.configured or cj_order_id.startswith("DRYRUN-"):
            return None
        resp = requests.get(
            f"{CJ_BASE_URL}/shopping/order/getOrderDetail",
            headers=self._headers(),
            params={"orderId": cj_order_id},
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json().get("data") or {}
        track_num = str(data.get("trackNumber") or "").strip()
        if not track_num:
            return None
        raw_carrier = str(data.get("logisticName") or "").strip()
        ebay_carrier = map_ebay_carrier(raw_carrier)
        is_internal = is_internal_cj_tracking(track_num)
        return {
            "tracking_number": track_num,
            "carrier": ebay_carrier,
            "raw_carrier": raw_carrier or "UNKNOWN",
            "is_internal": is_internal,
        }
