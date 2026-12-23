"""What the HackerEarth platform runs on. An advisory is only flagged if it touches one of these or a tool in the
IT tools list. EDIT ME: something missing here means its advisories are dropped (logged as advisory_dropped).
(name, search terms), whole-word and case-insensitive; keep terms specific ("react" alone matches the verb)."""

STACK: list[tuple[str, list[str]]] = [
    ("AWS", ["aws", "amazon web services", "amazon linux", "amazon ec2", "amazon s3"]),
    # not "gcp": every Google bulletin id is GCP-<year>-<n>
    ("Google Cloud", ["google cloud", "compute engine", "cloud run", "cloud sql"]),
    ("Kubernetes", ["kubernetes", "google kubernetes engine", "gke", "amazon eks"]),
    ("Docker", ["docker", "containerd", "runc"]),
    ("Linux", ["linux kernel", "ubuntu", "openssl", "openssh", "glibc"]),
    ("Python", ["python", "cpython", "pypi"]),
    ("Django", ["django"]),
    ("Node.js", ["node.js", "nodejs", "npm"]),
    ("React", ["react.js", "reactjs", "react server components", "next.js"]),
    ("PostgreSQL", ["postgresql", "postgres"]),
    ("MySQL", ["mysql"]),
    ("Redis", ["redis"]),
    ("Nginx", ["nginx"]),
    ("GitHub", ["github"]),
    ("Google Chrome", ["google chrome", "chromium"]),
    ("OpenAI", ["openai"]),
    ("HubSpot", ["hubspot"]),
]
