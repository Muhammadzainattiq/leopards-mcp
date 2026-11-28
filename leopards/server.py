"""Leopards Courier eCom merchant API exposed as an MCP server.

Every tool maps to one endpoint from the Leopards "eCom Merchant APIs" v2.0
documentation. Responses are returned as Leopards sends them, in its
status / error / <payload> envelope.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_headers, get_http_request
from pydantic import BaseModel, Field

from . import config
from .client import LeopardsError, request

INSTRUCTIONS = """
Tools for Leopards Courier, a Pakistani courier, covering the eCom merchant
API: cities, booking packets (single and batch), tracking, cancellation, load
sheets, shipper advice, payments, tariffs, invoices, proof of delivery, and
shipper management.

Notes for callers:
- Cities are passed as numeric city IDs from `get_all_cities`, or 'self' to
  use the merchant's own city.
- Packet weight is in grams.
- Tracking / CN numbers look like `KI123456789` (two letters + digits).
- Dates are `yyyy-mm-dd`.
- Booking, batch booking, cancelling, and shipper advice change live
  shipments; confirm with the user first.
- The load sheet PDF comes back base64-encoded.
""".strip()

mcp = FastMCP(name="leopards", instructions=INSTRUCTIONS, version="1.0.0")


NO_CREDENTIALS_HELP = """
No Leopards API credentials were supplied with this request.

This server stores no credentials -- each user brings their own Leopards API
key and password, which are forwarded to Leopards and never retained. Supply
them in one of:

  Authorization: Bearer <api_key>:<api_password>          (preferred)
  x-api-key: <api_key>   and   x-api-password: <api_password>
  ?api_key=<api_key>&api_password=<api_password>          (last resort)

Generate them in your Leopards merchant portal under API Settings -> API
Management.
""".strip()


def _credentials() -> tuple[str, str]:
    """Resolve the caller's Leopards API key and password for this request.

    Read fresh from every request and forwarded as-is; never stored, cached,
    or logged.
    """
    headers = get_http_headers(include={"authorization"}) or {}

    authorization = headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        key, sep, password = authorization[7:].strip().partition(":")
        if sep and key.strip() and password.strip():
            return key.strip(), password.strip()

    key = (
        headers.get("x-api-key") or headers.get("x-leopards-api-key") or ""
    ).strip()
    password = (
        headers.get("x-api-password") or headers.get("x-leopards-api-password") or ""
    ).strip()
    if key and password:
        return key, password

    # Query string, for clients that expose no header configuration. Weakest
    # option: URLs end up in server and proxy logs.
    try:
        query = get_http_request().query_params
        key = (query.get("api_key") or "").strip()
        password = (query.get("api_password") or "").strip()
    except RuntimeError:
        key = password = ""
    if key and password:
        return key, password

    # Fallback for a private single-merchant deployment.
    return config.DEFAULT_API_KEY, config.DEFAULT_API_PASSWORD


async def _call(method: str, endpoint: str, **kwargs: Any) -> Any:
    key, password = _credentials()
    if not key or not password:
        raise ValueError(NO_CREDENTIALS_HELP)
    try:
        return await request(method, endpoint, key, password, **kwargs)
    except LeopardsError as exc:
        # Surface Leopards' own wording to the model rather than a stack trace.
        raise ValueError(str(exc)) from exc


def _csv(values: list[str], name: str, limit: int | None = None) -> str:
    cleaned = [v.strip() for v in values if v and v.strip()]
    if not cleaned:
        raise ValueError(f"{name} must contain at least one value.")
    if limit and len(cleaned) > limit:
        raise ValueError(f"Leopards accepts at most {limit} {name} per call; got {len(cleaned)}.")
    return ",".join(cleaned)


CityRef = Annotated[
    str,
    Field(description="Numeric city ID from get_all_cities, or 'self' for the merchant's own city."),
]


class Packet(BaseModel):
    """One packet to book. Field names match the Leopards API exactly."""

    booked_packet_weight: int = Field(description="Weight in grams, e.g. 2000.")
    booked_packet_no_piece: int = Field(description="Number of pieces.")
    booked_packet_collect_amount: float = Field(
        description="Cash to collect on delivery; 0 for prepaid."
    )
    origin_city: str = Field(description="Origin city ID, or 'self'.")
    destination_city: str = Field(description="Destination city ID, or 'self'.")
    consignment_name_eng: str = Field(description="Consignee (customer) name.")
    consignment_phone: str = Field(description="Consignee phone number.")
    consignment_address: str = Field(description="Consignee address.")
    special_instructions: str = Field(description="Instructions for the courier.")
    shipment_name_eng: str = Field(
        "self", description="Shipper name, or 'self' for the account's company name."
    )
    shipment_email: str = Field(
        "self", description="Shipper email, or 'self' for the account's email."
    )
    shipment_phone: str = Field(
        "self", description="Shipper phone, or 'self' for the account's phone."
    )
    shipment_address: str = Field(
        "self", description="Shipper address, or 'self' for the account's address."
    )
    booked_packet_order_id: str | None = Field(None, description="Merchant's order ID.")
    booked_packet_vol_weight_w: int | None = Field(None, description="Volumetric width.")
    booked_packet_vol_weight_h: int | None = Field(None, description="Volumetric height.")
    booked_packet_vol_weight_l: int | None = Field(None, description="Volumetric length.")
    shipment_id: int | None = Field(
        None, description="Shipper ID (from create_shipper / get_shipper_details), if booking for a sub-shipper."
    )
    consignment_email: str | None = Field(None, description="Consignee email.")
    consignment_phone_two: str | None = Field(None, description="Consignee second phone.")
    consignment_phone_three: str | None = Field(None, description="Consignee third phone.")
    shipment_type: str | None = Field(
        None, description="Shipment type name; Leopards defaults to 'overnight'."
    )
    custom_data: list[dict[str, Any]] | None = Field(
        None, description='Optional extra key/value data, e.g. [{"key1": "value1"}].'
    )
    return_address: str | None = Field(
        None, description="Return address; defaults to the shipper's address."
    )
    return_city: int | None = Field(
        None, description="Return city ID; defaults to the shipper's origin city."
    )
    is_vpc: int | None = Field(
        None, description="1 for VPC; booked_packet_order_id must then be a CN number."
    )


# --------------------------------------------------------------------------
# Get All Cities
# --------------------------------------------------------------------------
@mcp.tool
async def get_all_cities() -> dict:
    """List every Leopards city with its ID, shipment types, and whether it can
    be used as an origin and/or destination.

    Call this to find the numeric city IDs that booking and tariff tools need.
    """
    return await _call("POST", "getAllCities")


# --------------------------------------------------------------------------
# Track Booked Packet
# --------------------------------------------------------------------------
@mcp.tool
async def track_packets(
    track_numbers: Annotated[
        list[str], Field(description="One or more Leopards tracking (CN) numbers.")
    ],
) -> dict:
    """Track one or more packets: current status, details, and full tracking history."""
    return await _call(
        "POST", "trackBookedPacket", data={"track_numbers": _csv(track_numbers, "track_numbers")}
    )


# --------------------------------------------------------------------------
# Book a Packet
# --------------------------------------------------------------------------
@mcp.tool
async def book_packet(packet: Packet) -> dict:
    """Book a single packet and get back its tracking number and slip link.

    This creates a real shipment on the merchant's Leopards account. Confirm
    the details with the user before calling it.
    """
    return await _call("POST", "bookPacket", data=packet.model_dump(exclude_none=True))


# --------------------------------------------------------------------------
# Batch Book Packet
# --------------------------------------------------------------------------
@mcp.tool
async def batch_book_packets(
    packets: Annotated[list[Packet], Field(description="Packets to book in one call.")],
) -> dict:
    """Book several packets in one call; returns a tracking number and slip link per packet.

    This creates real shipments. Confirm with the user first. Validation
    errors come back keyed by packet index ("bookPacket - 0", ...).
    """
    if not packets:
        raise ValueError("packets must contain at least one packet.")
    return await _call(
        "POST",
        config.BATCH_BOOK_PATH,
        data={"packets": [p.model_dump(exclude_none=True) for p in packets]},
    )


# --------------------------------------------------------------------------
# Cancel Booked Packets
# --------------------------------------------------------------------------
@mcp.tool
async def cancel_packets(
    cn_numbers: Annotated[list[str], Field(description="Tracking (CN) numbers to cancel.")],
) -> dict:
    """Cancel booked packets.

    Irreversible from this API's side; confirm with the user first.
    """
    return await _call(
        "POST", "cancelBookedPackets", data={"cn_numbers": _csv(cn_numbers, "cn_numbers")}
    )


# --------------------------------------------------------------------------
# Generate Load Sheet
# --------------------------------------------------------------------------
@mcp.tool
async def generate_load_sheet(
    cn_numbers: Annotated[list[str], Field(description="Tracking (CN) numbers to include.")],
    courier_name: Annotated[str, Field(description="Name of the Leopards courier collecting the parcels.")],
    courier_code: Annotated[str, Field(description="Code of the Leopards courier collecting the parcels.")],
) -> dict:
    """Generate a load sheet for a set of packets; returns its `load_sheet_id`.

    Pass the ID to `download_load_sheet` to get the sheet itself.
    """
    if not cn_numbers:
        raise ValueError("cn_numbers must contain at least one CN number.")
    return await _call(
        "POST",
        "generateLoadSheet",
        data={
            "cn_numbers": cn_numbers,
            "courier_name": courier_name,
            "courier_code": courier_code,
        },
    )


# --------------------------------------------------------------------------
# Download Load Sheet
# --------------------------------------------------------------------------
@mcp.tool
async def download_load_sheet(
    load_sheet_id: Annotated[int, Field(description="ID returned by generate_load_sheet.")],
    response_type: Annotated[
        Literal["PDF", "JSON"],
        Field(description="'PDF' for the printable sheet (base64), 'JSON' for its packet data."),
    ] = "PDF",
) -> dict:
    """Download a generated load sheet, as a base64 PDF or as JSON packet data."""
    if response_type == "PDF":
        return await _call(
            "POST",
            "downloadLoadSheet",
            data={"load_sheet_id": load_sheet_id, "response_type": "PDF"},
            json_format=False,
            expect="pdf",
        )
    return await _call(
        "POST",
        "downloadLoadSheet",
        data={"load_sheet_id": load_sheet_id, "response_type": "JSON"},
    )


# --------------------------------------------------------------------------
# Get Booked Packet Last Statuses By Date Range
# --------------------------------------------------------------------------
@mcp.tool
async def get_packet_last_statuses(
    from_date: Annotated[str, Field(description="Booking start date, yyyy-mm-dd.")],
    to_date: Annotated[str, Field(description="Booking end date, yyyy-mm-dd.")],
) -> dict:
    """List every packet booked in a date range with its latest status and COD value."""
    return await _call(
        "GET",
        "getBookedPacketLastStatus",
        data={"from_date": from_date, "to_date": to_date},
    )


# --------------------------------------------------------------------------
# Shipper Advice List
# --------------------------------------------------------------------------
@mcp.tool
async def get_shipper_advice_list(
    from_date: Annotated[str | None, Field(description="Start date, yyyy-mm-dd.")] = None,
    to_date: Annotated[str | None, Field(description="End date, yyyy-mm-dd.")] = None,
    origin_city: Annotated[int | None, Field(description="Origin city ID filter.")] = None,
    destination_city: Annotated[int | None, Field(description="Destination city ID filter.")] = None,
    cn_number: Annotated[str | None, Field(description="Filter to one tracking (CN) number.")] = None,
    product: Annotated[str | None, Field(description="Product filter, e.g. 'overnight'.")] = None,
    status: Annotated[str | None, Field(description="Status filter.")] = None,
    start: Annotated[int, Field(description="Pagination offset.")] = 0,
    length: Annotated[int, Field(description="Page size.")] = 100,
) -> dict:
    """List packets awaiting shipper advice (pending / undelivered parcels).

    Each entry carries the `id` and `cn_number` that `add_shipper_advices` needs.
    """
    # The guide documents two request shapes for this one endpoint (an older
    # from_date/to_date form and a newer paginated form). Both sets of keys are
    # sent so either variant of the backend reads the filters.
    return await _call(
        "POST",
        "shipperAdviceList",
        data={
            "from_date": from_date,
            "to_date": to_date,
            "origin_city": origin_city,
            "destination_city": destination_city,
            "dateFrom": from_date or "",
            "toDate": to_date or "",
            "origionID": origin_city if origin_city is not None else "",
            "destinationID": destination_city if destination_city is not None else "",
            "Cn_number": cn_number or "",
            "product": product or "",
            "status": status or "",
            "start": start,
            "length": length,
        },
    )


# --------------------------------------------------------------------------
# Add Shipper Advices
# --------------------------------------------------------------------------
class ShipperAdvice(BaseModel):
    id: int = Field(description="Advice row ID from get_shipper_advice_list.")
    cn_number: str = Field(description="Tracking (CN) number.")
    shipper_advice_status: Literal["RA", "RT"] = Field(
        description="'RA' = re-attempt delivery, 'RT' = return to shipper."
    )
    shipper_remarks: str = Field(description="Remarks for Leopards.")


@mcp.tool
async def add_shipper_advices(
    advices: Annotated[list[ShipperAdvice], Field(description="Advice entries to submit.")],
) -> dict:
    """Tell Leopards what to do with pending parcels: re-attempt (RA) or return (RT).

    This changes how live shipments are handled; confirm with the user first.
    """
    if not advices:
        raise ValueError("advices must contain at least one entry.")
    return await _call(
        "POST", "updateShipperAdvice", data={"data": [a.model_dump() for a in advices]}
    )


# --------------------------------------------------------------------------
# Activity Log
# --------------------------------------------------------------------------
@mcp.tool
async def get_activity_log(
    cn_number: Annotated[str | None, Field(description="Filter to one tracking (CN) number.")] = None,
    product: Annotated[str | None, Field(description="Product filter.")] = None,
    status: Annotated[str | None, Field(description="Status filter.")] = None,
    start: Annotated[int, Field(description="Pagination offset.")] = 0,
    length: Annotated[int, Field(description="Page size.")] = 100,
) -> dict:
    """List the shipper advice activity log: advices already given and their outcome."""
    return await _call(
        "POST",
        "activityLog",
        data={
            "Cn_number": cn_number or "",
            "product": product or "",
            "status": status or "",
            "start": start,
            "length": length,
        },
    )


# --------------------------------------------------------------------------
# Get Shipment Details By Order ID(s)
# --------------------------------------------------------------------------
@mcp.tool
async def get_shipment_details_by_order_ids(
    order_ids: Annotated[list[str], Field(description="Merchant order IDs (booked_packet_order_id).")],
) -> dict:
    """Look up shipments by the merchant's own order IDs instead of tracking numbers."""
    if not order_ids:
        raise ValueError("order_ids must contain at least one order ID.")
    return await _call(
        "POST", "getShipmentDetailsByOrderID", data={"shipment_order_id": order_ids}
    )


# --------------------------------------------------------------------------
# Get All Banks
# --------------------------------------------------------------------------
@mcp.tool
async def get_bank_list() -> dict:
    """List banks with their IDs, for the `bank_id` of `create_shipper`."""
    # GET only: the live API answers POST with 405.
    return await _call("GET", "getBankList")


# --------------------------------------------------------------------------
# Create Shipper
# --------------------------------------------------------------------------
@mcp.tool
async def create_shipper(
    shipment_name: Annotated[str, Field(description="Shipper (business) name.")],
    shipment_phone: Annotated[str, Field(description="Shipper phone.")],
    shipment_address: Annotated[str, Field(description="Shipper address.")],
    city_id: Annotated[int, Field(description="Shipper city ID from get_all_cities.")],
    bank_id: Annotated[int, Field(description="Bank ID from get_bank_list.")],
    shipment_email: Annotated[str | None, Field(description="Shipper email.")] = None,
    bank_account_no: Annotated[str | None, Field(description="Bank account number.")] = None,
    bank_account_title: Annotated[str | None, Field(description="Bank account title.")] = None,
    bank_branch: Annotated[str | None, Field(description="Bank branch.")] = None,
    bank_account_iban_no: Annotated[str | None, Field(description="IBAN.")] = None,
    cnic: Annotated[str | None, Field(description="Shipper CNIC.")] = None,
    return_address: Annotated[str | None, Field(description="Return address.")] = None,
) -> dict:
    """Create a new shipper (sub-account) under the merchant; returns its shipment ID.

    Confirm with the user first.
    """
    return await _call(
        "POST",
        "createShipper",
        data={
            "shipment_name": shipment_name,
            "shipment_email": shipment_email,
            "shipment_phone": shipment_phone,
            "shipment_address": shipment_address,
            "bank_id": bank_id,
            "bank_account_no": bank_account_no,
            "bank_account_title": bank_account_title,
            "bank_branch": bank_branch,
            "bank_account_iban_no": bank_account_iban_no,
            "city_id": city_id,
            "cnic": cnic,
            "return_address": return_address,
        },
    )


# --------------------------------------------------------------------------
# Get Shipper Details
# --------------------------------------------------------------------------
@mcp.tool
async def get_shipper_details(
    request_param: Annotated[
        str, Field(description="Field to search shippers by, e.g. 'shipment_id' or 'shipment_name_eng'.")
    ],
    request_value: Annotated[str, Field(description="Value to match.")],
) -> dict:
    """Look up shippers on the account by a field and value."""
    return await _call(
        "GET",
        "getShipperDetails",
        data={"request_param": request_param, "request_value": request_value},
    )


# --------------------------------------------------------------------------
# Get Payment Details By CN Number(s)
# --------------------------------------------------------------------------
@mcp.tool
async def get_payment_details(
    cn_numbers: Annotated[list[str], Field(description="Up to 50 tracking (CN) numbers.")],
) -> dict:
    """Check COD payment status for packets: whether paid, amount, and invoice / cheque details."""
    return await _call(
        "GET", "getPaymentDetails", data={"cn_numbers": _csv(cn_numbers, "cn_numbers", 50)}
    )


# --------------------------------------------------------------------------
# Get Shipping Charges
# --------------------------------------------------------------------------
@mcp.tool
async def get_shipping_charges(
    cn_numbers: Annotated[list[str], Field(description="Up to 50 tracking (CN) numbers.")],
) -> dict:
    """Get the shipping charges Leopards billed for already booked packets."""
    return await _call(
        "GET", "getShippingCharges", data={"cn_numbers": _csv(cn_numbers, "cn_numbers", 50)}
    )


# --------------------------------------------------------------------------
# Get Tariff Details
# --------------------------------------------------------------------------
@mcp.tool
async def get_tariff_details(
    packet_weight: Annotated[int, Field(description="Weight in grams.")],
    shipment_type: Annotated[str, Field(description="Shipment type ID.")],
    origin_city: Annotated[int, Field(description="Origin city ID.")],
    destination_city: Annotated[int, Field(description="Destination city ID.")],
    cod_amount: Annotated[
        float,
        Field(description="COD amount; 0 for prepaid. Include it to get charges with cash handling."),
    ] = 0,
) -> dict:
    """Quote the shipping charges for a packet before booking it."""
    return await _call(
        "GET",
        "getTariffDetails",
        data={
            "packet_weight": packet_weight,
            "shipment_type": shipment_type,
            "origin_city": origin_city,
            "destination_city": destination_city,
            "cod_amount": cod_amount,
        },
    )


# --------------------------------------------------------------------------
# Invoices List
# --------------------------------------------------------------------------
@mcp.tool
async def get_invoices() -> dict:
    """List payment invoices / cheques Leopards has issued to the merchant."""
    return await _call("GET", "getInvoices")


# --------------------------------------------------------------------------
# Get Electronic Proof Of Delivery
# --------------------------------------------------------------------------
@mcp.tool
async def get_proof_of_delivery(
    cn_numbers: Annotated[list[str], Field(description="Up to 50 tracking (CN) numbers.")],
) -> dict:
    """Get electronic proof of delivery: receiver name and relation, GPS location,
    signature image URL, and delivery activity."""
    return await _call(
        "GET",
        "getElectronicProofOfDelivery",
        data={"cn_number": _csv(cn_numbers, "cn_numbers", 50)},
    )
