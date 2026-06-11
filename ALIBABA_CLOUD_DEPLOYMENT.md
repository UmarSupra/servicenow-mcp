# Alibaba Cloud Deployment Guide for ServiceNow MCP

This guide covers deploying the ServiceNow MCP server on Alibaba Cloud ECS and connecting it to IBM systems.

## Prerequisites

- Alibaba Cloud ECS instance (Ubuntu 20.04+ or similar)
- Docker and Docker Compose installed
- Public IP or domain name
- SSL/TLS certificates (for production)
- ServiceNow instance credentials
- IBM system connection details

## Port Configuration

The application uses two configurable ports via `.env`:

| Variable | Default | Purpose | Cloud Consideration |
|----------|---------|---------|---------------------|
| `SERVICENOW_MCP_PORT` | 8080 | Internal MCP container port | Not exposed to internet |
| `SERVICENOW_MCP_TLS_PORT` | 8443 | External HTTPS port on host | Must be allowed in security group |

**Important**: The Caddy container always listens on port 8443 internally. The `SERVICENOW_MCP_TLS_PORT` variable controls which HOST port maps to that container port.

### Port Mapping Examples

```bash
# Standard HTTPS (recommended for production)
SERVICENOW_MCP_TLS_PORT=443

# Custom port (if 443 is in use)
SERVICENOW_MCP_TLS_PORT=9443

# Default (for testing)
SERVICENOW_MCP_TLS_PORT=8443
```

## Alibaba Cloud Security Group Configuration

Configure your ECS security group to allow inbound traffic:

### Required Rules

| Rule | Protocol | Port Range | Source | Purpose |
|------|----------|------------|--------|---------|
| Allow HTTPS | TCP | 443 (or your `SERVICENOW_MCP_TLS_PORT`) | IBM system IP/CIDR | MCP API access |
| Allow SSH | TCP | 22 | Your admin IP | Server management |

### Optional Rules (for monitoring)

| Rule | Protocol | Port Range | Source | Purpose |
|------|----------|------------|--------|---------|
| Allow HTTP | TCP | 80 | 0.0.0.0/0 | HTTP to HTTPS redirect (if needed) |

**Security Best Practice**: Restrict the HTTPS port to only the IBM system's IP addresses or CIDR ranges, not 0.0.0.0/0.

## Deployment Steps

### 1. Prepare the ECS Instance

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Install Docker Compose
sudo apt install docker-compose -y

# Add your user to docker group
sudo usermod -aG docker $USER
newgrp docker
```

### 2. Clone and Configure

```bash
# Clone the repository
git clone <your-repo-url>
cd servicenow-mcp

# Copy and configure environment
cp .env.example .env
nano .env
```

### 3. Configure `.env` for Alibaba Cloud

```bash
# ServiceNow Configuration
SERVICENOW_INSTANCE_URL=https://yourinstance.service-now.com
SERVICENOW_AUTH_MODE=oauth
SERVICENOW_CLIENT_ID=your_client_id
SERVICENOW_CLIENT_SECRET=your_client_secret

# Bearer token for IBM system authentication
# Generate with: openssl rand -hex 32
SERVICENOW_MCP_BEARER_TOKEN=your_generated_token_here

# Port Configuration
SERVICENOW_MCP_PORT=8080
SERVICENOW_MCP_TLS_PORT=443  # or your custom port

# TLS Configuration
# Set to your ECS public IP or domain name
SERVICENOW_MCP_TLS_HOST=your-domain.com  # or ECS public IP

# Enable writes if needed (default: disabled for safety)
SERVICENOW_MCP_ALLOW_WRITES=0

# Logging
SERVICENOW_MCP_LOG_LEVEL=INFO
```

### 4. TLS Certificate Setup

#### Option A: Self-Signed Certificates (Testing Only)

The default configuration uses Caddy's internal CA. IBM systems will need to trust the Caddy root certificate.

```bash
# Start the services
docker-compose up -d

# Extract Caddy's root certificate
docker cp servicenow-mcp-caddy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt

# Share this certificate with IBM system administrators
```

#### Option B: Production Certificates (Recommended)

For production, use real SSL certificates:

```bash
# Create certificates directory
mkdir -p certs

# Copy your certificates
cp /path/to/your/cert.pem certs/
cp /path/to/your/key.pem certs/

# Update Caddyfile to use real certificates
# Edit Caddyfile and replace:
#   tls internal
# with:
#   tls /etc/caddy/certs/cert.pem /etc/caddy/certs/key.pem
```

#### Option C: Let's Encrypt (If you have a domain)

Update `Caddyfile`:

```caddyfile
https://your-domain.com:443 {
    # Caddy will automatically obtain Let's Encrypt certificates
    # Remove 'tls internal' line
    
    reverse_proxy servicenow-mcp:{$SERVICENOW_MCP_PORT:8080} {
        flush_interval -1
        transport http {
            read_timeout 120s
        }
    }
    
    log {
        output stdout
        format json
    }
}
```

### 5. Start the Services

```bash
# Build and start
docker-compose up -d

# Check logs
docker-compose logs -f

# Verify health
curl -k https://localhost:443/healthz
```

### 6. Test Connectivity

```bash
# From the ECS instance
curl -k -X POST https://localhost:443/mcp \
  -H "Authorization: Bearer YOUR_BEARER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"test","version":"1.0.0"}}}'

# From IBM system (replace with your domain/IP)
curl -X POST https://your-domain.com:443/mcp \
  -H "Authorization: Bearer YOUR_BEARER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"ibm-system","version":"1.0.0"}}}'
```

## IBM Integration Configuration

### IBM System Requirements

The IBM system connecting to this MCP server must:

1. **Support HTTPS**: Make HTTPS POST requests to `https://your-domain.com:443/mcp`
2. **Send Bearer Token**: Include `Authorization: Bearer YOUR_TOKEN` header on every request
3. **Trust TLS Certificate**: 
   - For self-signed: Import and trust the Caddy root certificate
   - For production certs: Should work automatically if using trusted CA
4. **Support MCP Protocol**: Implement the Model Context Protocol (Streamable HTTP transport)

### IBM Connection Configuration

Provide IBM administrators with:

```json
{
  "mcp_endpoint": "https://your-domain.com:443/mcp",
  "authentication": {
    "type": "bearer",
    "token": "YOUR_BEARER_TOKEN_HERE"
  },
  "headers": {
    "Authorization": "Bearer YOUR_BEARER_TOKEN_HERE",
    "Content-Type": "application/json",
    "Accept": "application/json"
  },
  "transport": "streamable-http",
  "protocol_version": "2024-11-05"
}
```

## Monitoring and Maintenance

### Health Checks

```bash
# Check container health
docker ps

# View logs
docker-compose logs -f servicenow-mcp
docker-compose logs -f caddy

# Check health endpoint
curl -k https://localhost:443/healthz
```

### Common Issues

#### Issue: Connection Refused from IBM System

**Solutions**:
1. Verify security group allows traffic from IBM IP
2. Check firewall rules: `sudo ufw status`
3. Verify service is running: `docker ps`
4. Test locally first: `curl -k https://localhost:443/healthz`

#### Issue: SSL Certificate Errors

**Solutions**:
1. For self-signed: Ensure IBM system trusts Caddy root certificate
2. For production: Verify certificate chain is complete
3. Check certificate matches hostname: `openssl s_client -connect your-domain.com:443`

#### Issue: 401 Unauthorized

**Solutions**:
1. Verify bearer token matches in `.env` and IBM configuration
2. Check token is being sent in Authorization header
3. Review logs: `docker-compose logs servicenow-mcp | grep -i auth`

#### Issue: Port Already in Use

**Solutions**:
1. Change `SERVICENOW_MCP_TLS_PORT` in `.env` to an available port
2. Update security group to allow the new port
3. Restart services: `docker-compose down && docker-compose up -d`

## Network Architecture

```
IBM System
    |
    | HTTPS (port 443 or custom)
    | Authorization: Bearer TOKEN
    |
    v
Alibaba Cloud Security Group
    |
    v
ECS Instance (Public IP)
    |
    v
Docker Network (servicenow-network)
    |
    +-- Caddy Container (TLS termination)
    |   - Listens on: 0.0.0.0:8443 (container)
    |   - Mapped to: host:${SERVICENOW_MCP_TLS_PORT}
    |   - Validates bearer token
    |   - Terminates TLS
    |
    +-- ServiceNow MCP Container
        - Listens on: 0.0.0.0:8080 (internal only)
        - Connects to: ServiceNow instance
        - Not exposed to internet
```

## Security Checklist

- [ ] Bearer token is strong (32+ random bytes)
- [ ] Security group restricts access to IBM IP ranges only
- [ ] Using production TLS certificates (not self-signed)
- [ ] `SERVICENOW_MCP_ALLOW_WRITES` is set appropriately
- [ ] ServiceNow OAuth credentials are secure
- [ ] Regular security updates applied to ECS instance
- [ ] Docker images are up to date
- [ ] Logs are monitored for suspicious activity
- [ ] Backup of configuration files exists

## Backup and Recovery

```bash
# Backup configuration
tar -czf servicenow-mcp-backup-$(date +%Y%m%d).tar.gz \
  .env docker-compose.yml Caddyfile certs/

# Backup Caddy data (certificates, etc.)
docker run --rm -v servicenow-mcp_caddy_data:/data \
  -v $(pwd):/backup alpine \
  tar -czf /backup/caddy-data-backup-$(date +%Y%m%d).tar.gz -C /data .

# Restore
tar -xzf servicenow-mcp-backup-YYYYMMDD.tar.gz
docker-compose up -d
```

## Performance Tuning

For high-traffic scenarios:

```bash
# In .env, adjust:
SERVICENOW_MCP_REQUEST_TIMEOUT=60  # Increase if ServiceNow is slow
SERVICENOW_MCP_DEFAULT_LIMIT=50    # Adjust based on IBM system needs

# Monitor resource usage
docker stats

# Scale if needed (requires load balancer)
docker-compose up -d --scale servicenow-mcp=3
```

## Support and Troubleshooting

For issues specific to:
- **ServiceNow connectivity**: Check ServiceNow instance status and credentials
- **IBM integration**: Verify IBM system can reach the endpoint and has correct token
- **Alibaba Cloud**: Check ECS instance status, security groups, and network configuration
- **Docker**: Review container logs and health checks

## Additional Resources

- [MCP Protocol Specification](https://modelcontextprotocol.io)
- [Caddy Documentation](https://caddyserver.com/docs/)
- [Alibaba Cloud ECS Documentation](https://www.alibabacloud.com/help/ecs)
- [ServiceNow REST API Documentation](https://developer.servicenow.com/dev.do)