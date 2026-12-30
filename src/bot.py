from __future__ import annotations

from typing import Any, Dict

from .cj_client import CJClient
from .config import Settings, load_product_config, load_settings
from .ebay_client import EbayClient
from .state_store import StateStore, mask_id
from .telegram_client import TelegramClient


def _process_telegram_callbacks(
    tg: TelegramClient,
    cj: CJClient,
    state: Dict[str, Any],
    settings: Settings,
    ebay_orders_by_id: Dict[str, Dict[str, Any]],
) -> None:
    offset = int(state.get("telegram_offset", 0))
    updates = tg.get_updates(offset=offset)
    if not updates:
        return

    for upd in updates:
        update_id = int(upd["update_id"])
        state["telegram_offset"] = max(int(state.get("telegram_offset", 0)), update_id + 1)

        cb = upd.get("callback_query")
        if not cb:
            continue

        # Sadece yetkili TELEGRAM_CHAT_ID kullanicisindan gelen butonlara yanit ver
        sender_chat_id = str(cb.get("message", {}).get("chat", {}).get("id", ""))
        if sender_chat_id != tg.chat_id:
            continue

        cb_id = str(cb["id"])
        data = str(cb.get("data", ""))
        msg_id = cb.get("message", {}).get("message_id")
        if ":" not in data:
            continue

        action, order_id = data.split(":", 1)
        order_state = state["orders"].get(order_id)
        if not order_state:
            tg.answer_callback(cb_id, "Sipariş durumu bulunamadı.")
            continue

        if order_state.get("status") != "AWAITING_APPROVAL":
            tg.answer_callback(cb_id, f"Zaten işlendi: {order_state.get('status')}")
            continue

        if action == "skip":
            order_state["status"] = "SKIPPED"
            tg.answer_callback(cb_id, "Sipariş atlandı.")
            if msg_id:
                tg.edit_message(msg_id, f"❌ <b>ATLANDI</b> — Sipariş: <code>{mask_id(order_id)}</code>")
            continue

        if action == "approve":
            if not settings.allow_cj_order_submit and not settings.dry_run:
                order_state["status"] = "APPROVED_MANUAL"
                tg.answer_callback(cb_id, "Onaylandı (manuel CJ gönderimi açık).")
                if msg_id:
                    tg.edit_message(
                        msg_id,
                        f"✅ <b>ONAYLANDI (Manuel Mod)</b>\n"
                        f"Sipariş: <code>{mask_id(order_id)}</code>\n"
                        f"ALLOW_CJ_ORDER_SUBMIT=false olduğu için CJ'ye oto gönderilmedi.",
                    )
                continue

            live_order = ebay_orders_by_id.get(order_id)
            if not live_order:
                tg.answer_callback(cb_id, "eBay siparişi henüz çekilemedi, sonraki turda tekrar dene.")
                continue

            try:
                res = cj.create_order(
                    ebay_order_id=order_id,
                    shipping_address=live_order["shippingAddress"],
                    cj_vid=order_state.get("cj_vid", ""),
                    quantity=int(order_state.get("cj_qty", 1)),
                    logistic_name=order_state.get("logistic_name", ""),
                )
                order_state["status"] = "SUBMITTED_TO_CJ"
                order_state["cj_order_id"] = res["cj_order_id"]
                tg.answer_callback(cb_id, "CJ siparişi oluşturuldu!")
                if msg_id:
                    tg.edit_message(
                        msg_id,
                        f"🚀 <b>CJ'YE GÖNDERİLDİ</b>\n"
                        f"eBay: <code>{mask_id(order_id)}</code>\n"
                        f"CJ ID: <code>{res['cj_order_id']}</code>\n"
                        f"Durum: {res['status']}",
                    )
            except Exception as exc:
                order_state["status"] = "ERROR"
                tg.answer_callback(cb_id, "Hata oluştu!")
                tg.send_notice(
                    f"⚠️ <b>CJ Gönderim Hatası</b> (<code>{mask_id(order_id)}</code>)\n"
                    f"Detay: <code>{str(exc)[:250]}</code>"
                )


def _check_new_orders(
    ebay_orders: list[Dict[str, Any]],
    cfg: Dict[str, Any],
    cj: CJClient,
    tg: TelegramClient,
    state: Dict[str, Any],
) -> None:
    defaults = cfg.get("defaults", {})
    products = cfg.get("products", {})
    fee_rate = float(defaults.get("ebay_fee_rate", 0.14))
    promoted_ad_rate = float(defaults.get("promoted_ad_rate", 0.0))
    payoneer_fee = float(defaults.get("payoneer_fee_usd", 1.0))

    for order in ebay_orders:
        order_id = order["orderId"]
        if order_id in state["orders"]:
            continue

        if len(order["lineItems"]) != 1:
            state["orders"][order_id] = {"status": "NEEDS_MANUAL_MULTI_ITEM"}
            tg.send_notice(
                f"🧩 <b>Çoklu ürün siparişi</b> (<code>{mask_id(order_id)}</code>) — "
                f"güvenlik için manuel kontrol et."
            )
            continue

        item = order["lineItems"][0]
        ebay_sku = item["sku"]
        product_cfg = products.get(ebay_sku)
        if not product_cfg:
            state["orders"][order_id] = {"status": "UNMAPPED_SKU"}
            tg.send_notice(
                f"⚠️ <b>Tanımsız SKU</b>: <code>{ebay_sku}</code> "
                f"(Sipariş: <code>{mask_id(order_id)}</code>) — config.yaml'a ekle."
            )
            continue

        cj_qty = int(item["quantity"]) * int(product_cfg.get("bundle_qty", 1))
        max_cost = float(product_cfg.get("max_total_cost_usd", 999.0)) * int(item["quantity"])
        min_profit = float(product_cfg.get("min_profit_usd", 0.0))
        dest_country = order["shippingAddress"].get("countryCode", defaults.get("default_shipping_country", "US"))

        estimate = cj.estimate_order_cost(
            cj_vid=product_cfg.get("cj_vid", ""),
            quantity=cj_qty,
            dest_country=dest_country,
            preferred_logistic=product_cfg.get("preferred_logistic", ""),
            fallback_cost_usd=float(product_cfg.get("max_total_cost_usd", 12.0)) * 0.85 * int(item["quantity"]),
        )

        sale_total = float(order["orderTotalUsd"])
        ebay_fee = round(sale_total * fee_rate, 2)
        ad_fee = round(sale_total * promoted_ad_rate, 2)
        net_profit = round(sale_total - ebay_fee - ad_fee - payoneer_fee - estimate["total_usd"], 2)

        warnings = []
        if estimate["total_usd"] > max_cost:
            warnings.append(f"Maliyet tavanı aşıldı (${estimate['total_usd']:.2f} > ${max_cost:.2f})")
        if net_profit < min_profit:
            warnings.append(f"Kâr hedefin altında (${net_profit:.2f} < ${min_profit:.2f})")
        if estimate.get("estimated"):
            warnings.append("Tahmini maliyet (DRY_RUN veya cj_vid boş)")

        warn_block = ("\n⚠️ " + "\n⚠️ ".join(warnings)) if warnings else ""
        # NOT: Public repoda gizlilik icin alici adi/adresi Telegram mesajina kisa ulke/eyalet olarak yazilir.
        state_code = order["shippingAddress"].get("stateOrProvince", "")
        ad_line = f" (PLS %{promoted_ad_rate * 100:.0f}: ${ad_fee:.2f})" if promoted_ad_rate > 0 else ""
        msg_text = (
            f"🛒 <b>Yeni eBay Siparişi</b>\n"
            f"Sipariş: <code>{mask_id(order_id)}</code> | Hedef: <b>{dest_country}-{state_code}</b>\n"
            f"Ürün: <b>{product_cfg.get('name', ebay_sku)}</b>\n"
            f"CJ SKU: <code>{product_cfg.get('cj_sku', '')}</code> (Adet: <b>{cj_qty}</b>)\n\n"
            f"💵 Satış: <b>${sale_total:.2f}</b>\n"
            f"📦 CJ Maliyet: <b>${estimate['total_usd']:.2f}</b> "
            f"(Ürün ${estimate['product_usd']:.2f} + Kargo ${estimate['shipping_usd']:.2f})\n"
            f"💳 Kesintiler: eBay ${ebay_fee:.2f}{ad_line} + Payoneer ${payoneer_fee:.2f}\n"
            f"🚚 Hat: <code>{estimate['logistic_name']}</code>\n"
            f"📈 Tahmini Net Kâr: <b>${net_profit:.2f}</b>{warn_block}"
        )

        msg_id = tg.send_order_approval(msg_text, order_id)
        state["orders"][order_id] = {
            "status": "AWAITING_APPROVAL",
            "sku": ebay_sku,
            "cj_vid": product_cfg.get("cj_vid", ""),
            "cj_qty": cj_qty,
            "logistic_name": estimate["logistic_name"],
            "telegram_message_id": msg_id,
            "line_items": order["lineItems"],
        }
        print(f"[INFO] Yeni siparis islendi: {mask_id(order_id)} -> AWAITING_APPROVAL")


def _sync_tracking(
    cj: CJClient,
    ebay: EbayClient,
    tg: TelegramClient,
    state: Dict[str, Any],
) -> None:
    for order_id, info in state.get("orders", {}).items():
        if info.get("status") != "SUBMITTED_TO_CJ":
            continue
        cj_order_id = info.get("cj_order_id", "")
        if not cj_order_id:
            continue

        track = cj.get_tracking(cj_order_id)
        if not track:
            continue

        # VTR korumasi: CJP... dahili numarasi veya bilinmeyen carrier ise eBay'e korlemesine yukleme
        if track.get("is_internal") or track.get("carrier") == "OTHER":
            if not info.get("last_mile_warned"):
                info["last_mile_warned"] = True
                info["internal_tracking"] = track["tracking_number"]
                tg.send_notice(
                    f"⚠️ <b>Tracking VTR Koruması</b> (<code>{mask_id(order_id)}</code>)\n"
                    f"CJ dahili/tanınmayan takip no geldi: <code>{track['tracking_number']}</code> "
                    f"(<code>{track.get('raw_carrier', 'UNKNOWN')}</code>)\n"
                    f"eBay VTR metriğini bozmamak için otomatik yüklenmedi.\n"
                    f"3–5 gün içinde <b>17TRACK / CJ</b>'de <code>USPS</code> son mil numarası çıkınca eBay'e onu gir."
                )
                print(f"[WARN] Dahili tracking engellendi (VTR korumasi): {mask_id(order_id)}")
            continue

        ebay.upload_tracking(
            ebay_order_id=order_id,
            line_items=info.get("line_items", []),
            tracking_number=track["tracking_number"],
            carrier_code=track["carrier"],
        )
        info["status"] = "SHIPPED"
        info["tracking_number"] = track["tracking_number"]
        info["carrier"] = track["carrier"]
        tg.send_notice(
            f"📬 <b>Takip No eBay'e Yüklendi</b>\n"
            f"Sipariş: <code>{mask_id(order_id)}</code>\n"
            f"Taşıyıcı: <b>{track['carrier']}</b> | Tracking: <code>{track['tracking_number']}</code>"
        )
        print(f"[INFO] Tracking yuklendi: {mask_id(order_id)} ({track['carrier']})")


def main() -> None:
    settings = load_settings()
    cfg = load_product_config(settings.config_path)

    store = StateStore(
        gist_id=settings.state_gist_id,
        gist_token=settings.state_gist_token,
        local_path=settings.state_file_path,
    )
    tg = TelegramClient(settings.telegram_bot_token, settings.telegram_chat_id)
    cj = CJClient(settings.cj_api_key, dry_run=settings.dry_run)
    ebay = EbayClient(
        client_id=settings.ebay_client_id,
        client_secret=settings.ebay_client_secret,
        refresh_token=settings.ebay_refresh_token,
        env=settings.ebay_env,
        dry_run=settings.dry_run,
    )

    state = store.load()
    ebay_orders = ebay.fetch_new_orders()
    ebay_orders_by_id = {o["orderId"]: o for o in ebay_orders}

    # 1) Once Telegram'daki buton tiklamalarini isle
    _process_telegram_callbacks(tg, cj, state, settings, ebay_orders_by_id)
    # 2) Yeni eBay siparislerini kontrol edip Telegram onayi gonder
    _check_new_orders(ebay_orders, cfg, cj, tg, state)
    # 3) Kargolanan CJ siparislerinin takip numarasini eBay'e isle
    _sync_tracking(cj, ebay, tg, state)

    store.save(state)
    print(f"[OK] Tur tamamlandi. DRY_RUN={settings.dry_run} | Toplam takip edilen siparis={len(state['orders'])}")


if __name__ == "__main__":
    main()
