IMAGE ?= quay.io/higginsd/imagehost
TAG ?= SAR

build:
	podman build -t $(IMAGE):$(TAG) -f Containerfile .

push: build
	podman push $(IMAGE):$(TAG)
