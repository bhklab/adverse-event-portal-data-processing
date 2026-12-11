from pathlib import Path

configfile: "config/pipeline.yaml"

path_config = config["paths"]
dataset_config = config["dataset"]

RAWDATA = Path(path_config["raw_dir"])
PROCDATA = Path(path_config["proc_dir"])
RESULTS = Path(path_config["results_dir"])
SCRIPT_DIR = (
    Path(workflow.current_basedir.get_path_or_uri(secret_free=True)) / "workflow/scripts"
)

FINAL_DATASET = f"{str(dataset_config["version"])}_{dataset_config["id"]}"


# Final outputs the pipeline should produce
ALL_TARGETS = [
    RESULTS / "drug_adverse_events.json",
]


rule all:
    default_target: True
    input:
        ALL_TARGETS,


ANNOTATIONDB_FIELDS = [
    'cid',
    'title',
    'molecule_chembl_id',
    'fda_approval',
    'atc_code',
    'dailymed_label.unii',
    'dailymed_label.setid',
    'dailymed_label.spl_version',
    'dailymed_label.published_date',
    'dailymed_label.document_type',
    'dailymed_label.application_number',
    'dailymed_label.boxed_warning',
    'dailymed_label.warnings_and_precautions',
    'dailymed_label.adverse_reactions'
]

"""
    This rule extracts the cids of FDA approved drugs from annotationdb
    from /compound/all via the fda_approval flag. It then queries the
    /compound/many route to pull metadata for these FDA approved compounds
    and filters down to the compounds with atc_code beginning in L01
    or L02 (as these are usually considered cancer targeting drugs). The rule
    then outputs this final subset as a JSON into the PROCDATA folder in a
    file called    annotations.json with ONLY the fields indicated by the
    'ANNOTATIONDB_FIELDS'.

    NOTE: api key must be attached to API requests to ensure ATC codes
    are retrieved, with the AnnotationDB API key missing, ATC codes will
    never be part of the API responses
"""
rule fetch_annotationdb_annotations:
    output:
        annotationdb_outputs=PROCDATA / "annotations.json",
    params:
        fields=ANNOTATIONDB_FIELDS,
        settings=config["annotationdb"],
        api_keys=config["api_keys"]
    log:
        "logs/fetch_annotationdb_annotations.log",
    script:
        "workflow/scripts/fetch_annotationdb_annotations.py"

"""
    This rule fetches the ctcae excel file (xlsx) from the cancer.gov
    url and extracts the 'CTCAE v6.0 Clean Copy' tab as a new JSON output
    named ctcae.json
"""

rule fetch_ctcae_annotations:
    output:
        ctcae_outputs=RAWDATA / "ctcae.json"
    params:
        settings=config["sub_annotations"]["ctcae"]
    log:
        "logs/fetch_ctcae_annotations.log",
    script:
        "workflow/scripts/fetch_ctcae_annotations.py"

"""
    This rule creates a derivative of the annotations.json file that adds
    a list field called ctcae_ae which is derived by using thorough regex
    matching to see if any ctcae Medra terms (via "CTCAE v6.0 MedDRA 28.0 Term")
    can be found in the annotations.json "boxed_warning",
    "warnings_and_precautions" and/or "adverse_reactions" fields.
    If a term is matched, it appends it to the ctcae_ae    list which can
    be used as binary field to see if an adverse event exists for a specific drug
    downstream. The final file is output to PROCDATA as
    adverse_event_enrichment.json
"""
rule dailymed_enrichment:
    input:
        annotationdb_outputs=PROCDATA / "annotations.json",
        ctcae_outputs=RAWDATA / "ctcae.json"
    output:
        adverse_enrichments=PROCDATA / "adverse_event_enrichment.json"
    log:
        "logs/dailymed_enrichments.log",
    script:
        "workflow/scripts/dailymed_enrichments.py"

"""
    This last rule takes the adverse_event_enrichment.json file and
    adds a new timeline object which contains 4 object fields
    which provide information on adverse events    that should be noted.
    
    NOTE: An adverse event is classified as an occurence of either
    "boxed_warning", "warnings_and_precautions" or "adverse_reactions"

    Example timeline object fields:

    adverse_events: Adverse events that should be monitored and the days
        periods in which they may occur
    adverse_event_monitoring: General recurring adverse event monitoring
    adverse_event_triggered: An adverse event action/monitoring that
        occurs after a specific event occurs
    adverse_event_other: any adverse event that falls out of scope of
        the other categories

    timelined events added to the sub adverse event fields CANNOT overlap
    with each other, as each field should be reporting a unique
    charateristic of the timeline.


    To derive the sub fields/objects of the timeline object we sift
    through the "boxed_warning", "warnings_and_precautions" and
    "adverse_reactions"    to extract critical adverse event information.
    Here's an example:

    timeline: {
        "adverse_events": {
            "0-3": "Hyperammonemic encephalopathy (altered mental status, confusion, disorientation, coma, ataxia with elevated serum ammonia) began within 72 hours after starting the infusion. Withhold the drug and start ammonia-lowering therapy.",
            "9-14": "Neutrophil nadir commonly occurs 9 to 14 days after fluorouracil administration.",
            "56-63": "Hand-foot syndrome is generally observed after 8 to 9 weeks of administration but may occur earlier. Withhold for Grade 2 or 3."
        },
        "adverse_event_monitoring": {
            "7": "CBC weekly if the drug is given on a weekly or similar schedule; otherwise obtain CBC before each treatment cycle and as needed."
        },
        "adverse_event_triggered": {
            "0-90": "After the last dose: males with female partners of reproductive potential should use effective contraception for 3 months.",
            "0-180": "After the last dose: females of reproductive potential should use effective contraception for 6 months."
        },
        "adverse_event_other": {}
    }

    The final file is output to RESULTS as drug_adverse_events.json




"""
rule timeline_enrichment:
    input:
        adverse_enrichments=PROCDATA / "adverse_event_enrichment.json"
    output:
        timeline_outputs=RESULTS / "drug_adverse_events.json"
    params:
        settings=config["timeline"],
        api_keys=config["api_keys"],
    log:
        "logs/timeline_enrichments.log",
    script:
        "workflow/scripts/timeline_enrichments.py"
