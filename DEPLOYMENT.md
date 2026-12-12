# Set-to-Social deployment

This repository currently has no frontend to publish. The workflow is ready for an npm-built static frontend. It validates pull requests and can publish only the exact main checkout after a successful build. Pull requests never receive deployment credentials.

## Enable production

1. The repository owner protects main: require pull requests, one teammate's approval, and the Web CI check once GitHub has seen it. Disable force pushes and deletion. Keep this repository private; if the plan cannot enforce protection, leave production disabled until the team has a qualifying plan or repository.
2. In [Cloudflare Pages](https://developers.cloudflare.com/pages/get-started/direct-upload/), create a Direct Upload project named set-to-social with production branch main. Attach set-to-social.thrivesolution.ro under Custom domains after the first successful upload. Use this new project only; do not edit the existing ThriveSolution records.
3. Set the GitHub Actions variable CLOUDFLARE_ACCOUNT_ID and secret CLOUDFLARE_PAGES_API_TOKEN (Pages Write only on the target Cloudflare account). Never reuse an account-wide admin key. If the team prefers not to store a Cloudflare token in this shared repository, use the Cloudflare Git integration authorized by the repository owner instead; don't enable both deployment paths.
4. Commit the frontend package.json and package-lock.json, with an npm run build script that emits index.html. Set WEB_ROOT if the frontend is in a subdirectory, and WEB_OUTPUT if it builds somewhere other than dist (relative to WEB_ROOT).
5. After protection is enforced and the team is ready to publish, set CLOUDFLARE_PAGES_ENABLED to true and run the workflow on main or merge a reviewed PR. Verify the Pages production deployment and the custom-domain HTTPS response. Do not include private media, secrets or server code in the static build output.

For this hackathon, disclose AI assistance: Dot helped prepare this CI/deployment configuration.
