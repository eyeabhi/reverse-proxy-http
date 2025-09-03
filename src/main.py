import requests
import re
from flask import Flask, request, Response, abort, render_template_string

# --- Configuration ---
# This dictionary maps a public-facing prefix to the internal server address.
# For example, a request to /proxy/app1/some/path will be forwarded to http://127.0.0.1:8001/some/path
TARGETS = {
    # You can add more internal applications here
    # 'app_name': 'http://internal-ip:port'
    'internal_site': 'http://127.0.0.1:8000',
    'another_app': 'http://127.0.0.1:8002',
}

app = Flask(__name__)

# --- HTML Template for the Wrapper ---
# This is the webpage that will contain the iframe.
# It uses Tailwind CSS for styling.
WRAPPER_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Proxied Application</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
        body {
            font-family: 'Inter', sans-serif;
        }
        /* Simple scrollbar styling */
        ::-webkit-scrollbar {
            width: 8px;
            height: 8px;
        }
        ::-webkit-scrollbar-track {
            background: #1f2937;
        }
        ::-webkit-scrollbar-thumb {
            background: #4b5563;
            border-radius: 4px;
        }
        ::-webkit-scrollbar-thumb:hover {
            background: #6b7280;
        }
    </style>
</head>
<body class="bg-gray-900 text-white flex h-screen overflow-hidden">
    <!-- Sidebar -->
    <div class="bg-gray-800 w-64 p-5 flex flex-col flex-shrink-0">
        <div class="flex items-center space-x-3 mb-8">
            <svg class="h-8 w-8 text-indigo-400" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 7h12m0 0l-4-4m4 4l-4 4m0 6H4m0 0l4 4m-4-4l4-4" />
            </svg>
            <h1 class="text-xl font-bold">Flask Proxy</h1>
        </div>
        <nav class="flex flex-col space-y-2">
            <p class="text-xs text-gray-400 uppercase tracking-wider">Proxied Apps</p>
            {% for name, target in targets.items() %}
            <a href="/view/{{ name }}/" 
               class="px-4 py-2 rounded-lg text-gray-300 hover:bg-gray-700 hover:text-white transition-colors
               {% if name == active_app %}bg-indigo-600 text-white font-semibold{% endif %}">
               {{ name.replace('_', ' ').title() }}
            </a>
            {% endfor %}
        </nav>
        <div class="mt-auto text-center text-xs text-gray-500">
            <p>&copy; 2025 - Prototype</p>
        </div>
    </div>

    <!-- Main Content Area -->
    <main class="flex-1 flex flex-col bg-gray-900">
        <header class="bg-gray-800/50 backdrop-blur-sm border-b border-gray-700 p-4 flex items-center justify-between">
             <div class="bg-gray-700 rounded-full px-3 py-1 text-sm font-medium">
                Active App: <span class="font-bold text-indigo-300">{{ active_app }}</span>
             </div>
             <div class="text-sm text-gray-400">Target: <span class="font-mono bg-gray-700 px-2 py-1 rounded">{{ active_target }}</span></div>
        </header>
        <div class="flex-1 overflow-hidden p-4">
            <iframe src="/proxy/{{ active_app }}/{{ path }}" class="w-full h-full bg-white rounded-lg shadow-lg border-0"></iframe>
        </div>
    </main>
</body>
</html>
"""

def rewrite_urls(content, app_name, content_type):
    """
    Rewrites URLs in HTML, CSS, or JS content to point back to the proxy.
    This is a simple regex-based approach for demonstration.
    """
    if not any(t in content_type for t in ['html', 'css', 'javascript']):
        return content

    # The substitution function that prepends the proxy path
    def repl(m):
        # m.group(1) is the attribute name like 'href' or 'src'
        # m.group(2) is the quote (' or ")
        # m.group(3) is the path
        attr = m.group(1)
        quote = m.group(2)
        path = m.group(3)
        
        # Don't rewrite absolute URLs (http://, https://, //) or data URIs
        if path.startswith(('http', '//', 'data:', '#', 'mailto:')):
            return m.group(0) # Return the original match
        
        # If path starts with '/', it's root-relative
        if path.startswith('/'):
            new_path = f'/proxy/{app_name}{path}'
        # It's a relative path
        else:
            # For simplicity, this prototype assumes relative paths are relative
            # to the root. A more robust solution would need to know the current path.
            # This is a common challenge in proxying.
            # We will prepend the proxy path, assuming it's relative from the root.
            # This might break some complex relative paths (e.g., ../../style.css)
            new_path = f'/proxy/{app_name}/{path}'
            
        return f'{attr}={quote}{new_path}{quote}'

    # Regex to find href, src attributes with relative paths
    # It looks for href="/path", src='path', etc.
    # It avoids matching full URLs
    pattern = re.compile(r'\b(href|src)=(["\'])(?!https?://|//|data:|#|mailto:)(.*?)\2', re.IGNORECASE)
    content_str = content.decode('utf-8', errors='ignore')
    rewritten_content = pattern.sub(repl, content_str)
    
    return rewritten_content.encode('utf-8')


@app.route('/view/<app_name>/', defaults={'path': ''})
@app.route('/view/<app_name>/<path:path>')
def view_wrapper(app_name, path):
    """
    This route serves the main wrapper page with the sidebar and iframe.
    The iframe's src attribute points to the /proxy/ route.
    """
    if app_name not in TARGETS:
        abort(404, description=f"Proxy destination '{app_name}' not found.")
    
    return render_template_string(
        WRAPPER_TEMPLATE, 
        targets=TARGETS, 
        active_app=app_name, 
        active_target=TARGETS[app_name],
        path=path
    )


@app.route('/proxy/<app_name>/', defaults={'path': ''}, methods=['GET', 'POST', 'PUT', 'DELETE'])
@app.route('/proxy/<app_name>/<path:path>', methods=['GET', 'POST', 'PUT', 'DELETE'])
def proxy_content(app_name, path):
    """
    This is the core proxy route. It fetches content from the target,
    rewrites it if necessary, and serves it to be displayed in the iframe.
    """
    if app_name not in TARGETS:
        abort(404, description=f"Proxy destination '{app_name}' not found.")

    target_host = TARGETS[app_name]
    target_url = f"{target_host}/{path}"

    # Forward query parameters
    if request.query_string:
        target_url += '?' + request.query_string.decode('utf-8')

    # Forward request headers, excluding host
    headers = {key: value for (key, value) in request.headers if key.lower() != 'host'}
    headers['Host'] = target_host.split('//')[1] # Set the correct Host header for the target

    try:
        # Use stream=True to handle large files and streaming responses efficiently
        resp = requests.request(
            method=request.method,
            url=target_url,
            headers=headers,
            data=request.get_data(),
            cookies=request.cookies,
            allow_redirects=False, # We handle redirects manually if needed
            stream=True,
            timeout=20 # 20 second timeout
        )
    except requests.exceptions.RequestException as e:
        abort(502, description=f"Could not connect to backend server: {e}")

    # Exclude certain headers from being forwarded from the backend response
    excluded_headers = [
        'content-encoding', 'content-length', 'transfer-encoding', 'connection'
    ]
    response_headers = [
        (name, value) for (name, value) in resp.raw.headers.items()
        if name.lower() not in excluded_headers
    ]
    
    content_type = resp.headers.get('Content-Type', '').lower()

    # If content is text-based (HTML, CSS, JS), we read and rewrite URLs
    if any(t in content_type for t in ['html', 'css', 'javascript']):
        content = resp.content # Read the whole content for rewriting
        rewritten_content = rewrite_urls(content, app_name, content_type)
        return Response(rewritten_content, status=resp.status_code, headers=response_headers)

    # For all other content types (images, videos, fonts), stream directly
    else:
        def generate():
            for chunk in resp.iter_content(chunk_size=8192):
                yield chunk
        
        return Response(generate(), status=resp.status_code, headers=response_headers)


if __name__ == '__main__':
    print("Flask Reverse Proxy running.")
    print("This is a PROTOTYPE for learning purposes and is NOT production-ready.")
    print("\nAvailable proxy targets:")
    for name, target in TARGETS.items():
        print(f"  - http://127.0.0.1:5000/view/{name}/ -> {target}")
    
    # To test this, you need a simple web server running on port 8000.
    # You can start one easily with Python:
    # 1. Create a directory `test_site`
    # 2. Inside `test_site`, create an `index.html` file.
    # 3. Put some content in `index.html`, like `<h1>Hello from App 1</h1><img src="/logo.png">`
    # 4. Run `python -m http.server 8000` from inside the `test_site` directory.
    # 5. Then run this flask app and navigate to http://127.0.0.1:5000/view/internal_site/
    
    app.run(debug=True, port=5000)

