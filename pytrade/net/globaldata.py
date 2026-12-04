from datetime import datetime
from typing import Optional

from tqdm import tqdm

from pytrade.net.http import HttpRequest, _send_request
from pytrade.utils.retry import retry

BASE_URL = "https://apidata.globaldata.com/GlobalDataDisruptorOrthogonal"


def get_company_listing(
    token: str,
    display_name: str,
    include_subsidiaries: str,
    company_id: Optional[str] = None,
    company_name: Optional[str] = None,
    ticker: Optional[str] = None,
    entity_type: Optional[str] = None,
    company_type: Optional[str] = None,
    headquarters_country: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    page_number: Optional[str] = None,
    page_size: Optional[str] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {
        "TokenID": token,
        "DisplayName": display_name,
        "IncludeSubsidiaries": include_subsidiaries,
    }
    if company_id is not None:
        params["CompanyID"] = company_id
    if company_name is not None:
        params["CompanyName"] = company_name
    if ticker is not None:
        params["Ticker"] = ticker
    if entity_type is not None:
        params["EntityType"] = entity_type
    if company_type is not None:
        params["CompanyType"] = company_type
    if headquarters_country is not None:
        params["HeadQuarters_Country"] = headquarters_country
    if from_date is not None:
        params["FromDate"] = from_date
    if to_date is not None:
        params["ToDate"] = to_date
    if page_number is not None:
        params["PageNumber"] = page_number
    if page_size is not None:
        params["PageSize"] = page_size
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/api/Content/GetCompanyListing",
        params=params,
    )
    return retry(
        _send_request,
        args=(req,),
        initial_interval=retry_initial_interval,
        max_interval=retry_max_interval,
        max_tries=retry_max_tries,
        multiplier=retry_multiplier,
    ).json()


def get_company_filing_downloads(
    token: str,
    display_name: str,
    date_selection: str,
    include_subsidiaries: str,
    title: Optional[str] = None,
    filing_id: Optional[str] = None,
    company_id: Optional[str] = None,
    company_name: Optional[str] = None,
    filing_type: Optional[str] = None,
    ticker: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    page_number: Optional[str] = None,
    page_size: Optional[str] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> dict:
    params = {
        "TokenID": token,
        "DisplayName": display_name,
        "DateSelection": date_selection,
        "IncludeSubsidiaries": include_subsidiaries,
    }
    if title is not None:
        params["Title"] = title
    if filing_id is not None:
        params["FilingId"] = filing_id
    if company_id is not None:
        params["CompanyID"] = company_id
    if company_name is not None:
        params["CompanyName"] = company_name
    if filing_type is not None:
        params["FilingType"] = filing_type
    if ticker is not None:
        params["Ticker"] = ticker
    if from_date is not None:
        params["FromDate"] = from_date
    if to_date is not None:
        params["ToDate"] = to_date
    if page_number is not None:
        params["PageNumber"] = page_number
    if page_size is not None:
        params["PageSize"] = page_size
    req = HttpRequest(
        base_url=BASE_URL,
        endpoint="/api/Content/GetCompanyFilingDownloads",
        params=params,
    )
    return retry(
        _send_request,
        args=(req,),
        initial_interval=retry_initial_interval,
        max_interval=retry_max_interval,
        max_tries=retry_max_tries,
        multiplier=retry_multiplier,
    ).json()


def get_social_media_posts(
    token: str,
    display_name: str,
    sentiment: str = "All",
    date_selection: str = "Date",
    from_date: Optional[datetime] = None,
    to_date: Optional[datetime] = None,
    influencer_id: Optional[str] = None,
    company_id: Optional[str] = None,
    theme_id: Optional[str] = None,
    geography_id: Optional[str] = None,
    keyword: Optional[str] = None,
    contributor_handle_id: Optional[str] = None,
    concept_id: Optional[str] = None,
    hashtag_id: Optional[str] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> list:
    page_size = 1000
    page_number = 1
    num_pages = None
    all_records = []

    base_params = {
        "TokenID": token,
        "DisplayName": display_name,
        "Sentiment": sentiment,
        "DateSelection": date_selection,
        "PageSize": str(page_size),
    }
    if from_date is not None:
        base_params["FromDate"] = from_date.strftime("%d-%m-%Y")
    if to_date is not None:
        base_params["ToDate"] = to_date.strftime("%d-%m-%Y")
    if influencer_id is not None:
        base_params["InfluencerId"] = influencer_id
    if company_id is not None:
        base_params["CompanyId"] = company_id
    if theme_id is not None:
        base_params["ThemeId"] = theme_id
    if geography_id is not None:
        base_params["GeographyId"] = geography_id
    if keyword is not None:
        base_params["Keyword"] = keyword
    if contributor_handle_id is not None:
        base_params["ContributorHandleId"] = contributor_handle_id
    if concept_id is not None:
        base_params["ConceptId"] = concept_id
    if hashtag_id is not None:
        base_params["HashTagId"] = hashtag_id

    with tqdm(desc="Fetching social media posts", unit="page") as pbar:
        while True:
            params = {**base_params, "PageNumber": str(page_number)}
            req = HttpRequest(
                base_url=BASE_URL,
                endpoint="/api/Content/GetSocialMediaPosts",
                params=params,
            )
            response = retry(
                _send_request,
                args=(req,),
                initial_interval=retry_initial_interval,
                max_interval=retry_max_interval,
                max_tries=retry_max_tries,
                multiplier=retry_multiplier,
            ).json()

            records = response.get("Records", [])
            all_records.extend(records)
            pbar.update(1)

            if num_pages is None:
                details = response.get("TotalRecordsDetails", [{}])
                num_pages = details[0].get("NoOfPages", 1) if details else 1
                pbar.total = num_pages
                pbar.refresh()

            pbar.set_postfix(records=len(all_records))

            if page_number >= num_pages:
                break

            page_number += 1

    return all_records


def get_patents_listing(
    token: str,
    current_company_id: str,
    display_name: Optional[str] = None,
    current_company_name: Optional[str] = None,
    current_company_include_subsidiary: Optional[str] = None,
    keyword: Optional[str] = None,
    include_semantic_search: Optional[str] = None,
    publication_ids: Optional[str] = None,
    patent_id: Optional[str] = None,
    family_id: Optional[str] = None,
    sector: Optional[str] = None,
    cpc_classification: Optional[str] = None,
    ipc_classification: Optional[str] = None,
    application_numbers: Optional[str] = None,
    inventor_name: Optional[str] = None,
    priority_start_date: Optional[str] = None,
    priority_end_date: Optional[str] = None,
    priority_number: Optional[str] = None,
    title: Optional[str] = None,
    abstract: Optional[str] = None,
    claims: Optional[str] = None,
    description: Optional[str] = None,
    authority: Optional[str] = None,
    gd_theme: Optional[str] = None,
    sector_id: Optional[str] = None,
    theme_id: Optional[str] = None,
    document_type: Optional[str] = None,
    original_company_name: Optional[str] = None,
    original_company_id: Optional[str] = None,
    original_company_include_subsidiary: Optional[str] = None,
    published_start_date: Optional[str] = None,
    published_end_date: Optional[str] = None,
    application_start_date: Optional[str] = None,
    application_end_date: Optional[str] = None,
    retry_initial_interval: int = 1,
    retry_max_interval: Optional[int] = 60,
    retry_max_tries: Optional[int] = 3,
    retry_multiplier: float = 2,
) -> list:
    page_number = 1
    num_pages = None
    all_records = []

    base_params = {
        "TokenID": token,
        "CurrentCompanyID": current_company_id,
    }
    if display_name is not None:
        base_params["DisplayName"] = display_name
    if current_company_name is not None:
        base_params["CurrentCompanyName"] = current_company_name
    if current_company_include_subsidiary is not None:
        base_params["CurrentCompanyIncludeSubsidary"] = current_company_include_subsidiary
    if keyword is not None:
        base_params["Keyword"] = keyword
    if include_semantic_search is not None:
        base_params["IncludeSematicSearch"] = include_semantic_search
    if publication_ids is not None:
        base_params["PublicationIds"] = publication_ids
    if patent_id is not None:
        base_params["PatentID"] = patent_id
    if family_id is not None:
        base_params["FamilyID"] = family_id
    if sector is not None:
        base_params["Sector"] = sector
    if cpc_classification is not None:
        base_params["CPCClassification"] = cpc_classification
    if ipc_classification is not None:
        base_params["IPCClassification"] = ipc_classification
    if application_numbers is not None:
        base_params["ApplicationNumbers"] = application_numbers
    if inventor_name is not None:
        base_params["InventorName"] = inventor_name
    if priority_start_date is not None:
        base_params["PriorityStartDate"] = priority_start_date
    if priority_end_date is not None:
        base_params["PriorityEndDate"] = priority_end_date
    if priority_number is not None:
        base_params["PriorityNumber"] = priority_number
    if title is not None:
        base_params["Title"] = title
    if abstract is not None:
        base_params["Abstract"] = abstract
    if claims is not None:
        base_params["Claims"] = claims
    if description is not None:
        base_params["Description"] = description
    if authority is not None:
        base_params["Authority"] = authority
    if gd_theme is not None:
        base_params["GDTheme"] = gd_theme
    if sector_id is not None:
        base_params["SectorID"] = sector_id
    if theme_id is not None:
        base_params["ThemeID"] = theme_id
    if document_type is not None:
        base_params["DocumentType"] = document_type
    if original_company_name is not None:
        base_params["OriginalCompanyName"] = original_company_name
    if original_company_id is not None:
        base_params["OriginalCompanyID"] = original_company_id
    if original_company_include_subsidiary is not None:
        base_params["OriginalCompanyIncludeSubsidary"] = original_company_include_subsidiary
    if published_start_date is not None:
        base_params["PublishedStartDate"] = published_start_date
    if published_end_date is not None:
        base_params["PublishedEndDate"] = published_end_date
    if application_start_date is not None:
        base_params["ApplicationStartDate"] = application_start_date
    if application_end_date is not None:
        base_params["ApplicationEndDate"] = application_end_date

    with tqdm(desc="Fetching patents", unit="page") as pbar:
        while True:
            params = {**base_params, "PageNumber": str(page_number)}
            req = HttpRequest(
                base_url=BASE_URL,
                endpoint="/api/Content/GetPatentsListing",
                params=params,
            )
            response = retry(
                _send_request,
                args=(req,),
                initial_interval=retry_initial_interval,
                max_interval=retry_max_interval,
                max_tries=retry_max_tries,
                multiplier=retry_multiplier,
            ).json()

            records = response.get("Patents", [])
            all_records.extend(records)
            pbar.update(1)

            if num_pages is None:
                details = response.get("TotalRecordsDetails", [{}])
                num_pages = details[0].get("NoOfPages", 1) if details else 1
                pbar.total = num_pages
                pbar.refresh()

            pbar.set_postfix(records=len(all_records))

            if page_number >= num_pages:
                break

            page_number += 1

    return all_records